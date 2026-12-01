"""Webb-API och gränssnitt för den nya kärnan.

    python -m radar serve

Läser bara den nya databasen. Inga skrivningar sker via webben.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import date
from importlib import resources

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from . import __version__, auth
from .db import connect
from .authorizations import latest as latest_authorizations
from .calendar import next_report
from . import guarantee
from .fx import latest_rates
from . import history as history_module
from . import markers as marker_module
from . import sectors as sector_module
from .qualify import load_history, load_market, qualify, recent_financing
from .settings import Settings

BANDS = (("under_3", 0, 3), ("3_9", 3, 9), ("9_18", 9, 18), ("over_18", 18, None))
FLAG_TEXT = {
    "stale_report": "Senaste rapporten är äldre än 7 månader",
    "recent_period_burn_higher": "Senaste perioden bränner snabbare än snittet",
    "recent_period_burning": "Kassaflödespositivt totalt, men senaste perioden bränner",
    "ltm_distorted": "Tolv månader bränner mer än tre gånger så mycket som i år (troligen en engångsrörelse): "
                     "huvudtalet är försiktigt, runway i senaste takt visas bredvid",
    "ltm_one_off": "Tolv månader positiva (troligen engångspost) men innevarande år bränner: burn räknas på innevarande år",
    "unconverted_currency": "Finansiering i annan valuta räknas inte: växelkurs saknas",
    "secured_pro_forma": "Annonserad emission delvis säkrad (åtaganden och garantier): se pro forma-runway",
    "investing_as_capex": "Investeringar uppskattade från investeringsflödet",
    "includes_short_term_investments": "Likviditeten inkluderar kortfristiga placeringar",
    "cash_exhausted_since_report": "Kassan borde vara slut sedan rapporten: kontrollera ny finansiering",
    "raise_announced": "En emission eller finansiering är annonserad men inte genomförd",
    "post_period_inflows": "Inbetalningar efter perioden som rapporten nämner (t.ex. försäljning, förlikning) är tillagda kassan",
    "post_period_outflows": "Utbetalningar efter perioden (t.ex. amortering) är avdragna från kassan",
    "debt_due_within_12m": "Lån förfaller inom 12 månader: runway efter amortering är klart kortare",
    "financing_received": "Genomförd finansiering efter rapporten ingår i runway",
    "credit_reserve": "Outnyttjad kredit finns: runway inklusive kredit visas separat",
    "structural_change": "Bolaget har förändrats efter rapporten (t.ex. omvänt förvärv eller fusion): "
                         "kontrollera manuellt, rapportens siffror kan vara inaktuella",
    "public_offer": "Ett offentligt bud på bolaget är annonserat eller genomfört",
    "delisting": "Avnotering eller byte av handelsplats är annonserad eller genomförd",
    "acute": "Akut: under 1 mån. Kassan räcker mindre än en månad enligt senaste rapporten. "
             "Bolaget behöver kapital nu eller har kreditlöften (visas om de finns i rapporten).",
}
BAND_TEXT = {"raising": "Annonserad finansiering, väntar på utfall", "acute": "Akut: under 1 mån",
             "structural": "Bud, fusion eller avnotering: kontrollera manuellt, rapportens siffror kan vara inaktuella"}
PROSPECT_BANDS = ("3_9", "under_3", "acute")


def band(row: dict) -> str:
    if row["status"] != "ok":
        return "missing"
    if row["cash_flow_positive"]:
        return "positive"
    # Bolaget har ändrats efter rapporten (siffrorna är inte tillförlitliga) eller är på väg att
    # köpas upp eller avnoteras: inget att kontakta förrän någon har tittat manuellt.
    if any(flag in row["flags"] for flag in ("structural_change", "public_offer", "delisting")):
        return "structural"
    if "raise_announced" in row["flags"]:
        return "raising"  # annonserad men inte genomförd: egen kategori
    value = row["runway_today"]
    refinanced = "financing_received" in row["flags"] and (value or 0) > 0
    if "cash_exhausted_since_report" in row["flags"] and not refinanced:
        return "exhausted"
    if "acute" in row["flags"] or (value is not None and value < 1):
        return "acute"
    for name, low, high in BANDS:
        if value >= low and (high is None or value < high):
            return name
    return "missing"


def latest_rows(connection: sqlite3.Connection) -> list[dict]:
    rows = connection.execute(
        """SELECT c.id, c.name, c.market, c.segment, r.document_id, r.title, r.published_at, rr.result_json
           FROM companies c
           JOIN reports r ON r.company_id = c.id
           JOIN runway_results rr ON rr.document_id = r.document_id
           WHERE r.document_id = (SELECT r2.document_id FROM reports r2
                                  JOIN runway_results x ON x.document_id = r2.document_id
                                  WHERE r2.company_id = c.id
                                  ORDER BY r2.published_at DESC, r2.document_id ASC LIMIT 1)""").fetchall()
    items = []
    for row in rows:
        result = json.loads(row["result_json"])
        item = {
            "id": row["id"], "name": row["name"], "market": row["market"], "segment": row["segment"],
            "document_id": row["document_id"], "report_title": row["title"],
            "published_at": row["published_at"], "status": result.get("status"),
            "runway_today": result.get("runway_today"), "runway_at_report": result.get("runway_at_report"),
            "monthly_burn": result.get("monthly_burn"), "cash": result.get("cash"),
            "cash_flow_positive": result.get("cash_flow_positive", False),
            "months_since_report": result.get("months_since_report"),
            "period_end": result.get("period_end"), "flags": result.get("flags", []),
            "recent_monthly_burn": result.get("recent_monthly_burn"),
            "recent_runway_today": result.get("recent_runway_today"),
            "runway_cash_today": result.get("runway_cash_today"),
            "cash_today": result.get("cash_today"), "currency": result.get("currency"),
            "burn_basis": result.get("burn_basis"), "ltm": result.get("ltm"),
            "secured_financing": result.get("secured_financing", 0.0), "runway_pro_forma": result.get("runway_pro_forma"),
            "equity_after_report": result.get("equity_after_report", 0.0),
            "debt_after_report": result.get("debt_after_report", 0.0),
            "equity_announced": result.get("equity_announced", 0.0),
            "debt_announced": result.get("debt_announced", 0.0),
            "confirmed_financing": result.get("confirmed_financing", 0.0),
            "announced_financing": result.get("announced_financing", 0.0),
            "financing_events": result.get("financing_events", []),
            "post_period_outflows": result.get("post_period_outflows", 0.0),
            "reported_inflows_after_period": result.get("reported_inflows_after_period", 0.0),
            "debt_due_12m": result.get("debt_due_12m"),
            "runway_after_debt": result.get("runway_after_debt"),
            "available_credit": result.get("available_credit", 0.0),
            "runway_with_credit": result.get("runway_with_credit"),
            "structural_events": result.get("structural_events", []),
        }
        item["band"] = band(item)
        items.append(item)
    _attach_changes(connection, items)
    _attach_signals(connection, items)
    return items


def _attach_signals(connection: sqlite3.Connection, items: list[dict]) -> None:
    """Markörer och viktigaste kapitalsignalen (markers.py) samt bransch (sectors.py) per bolag."""
    marker_module.attach(connection, items, load_history(connection), date.today().isoformat())
    sectors = sector_module.load(connection)
    for item in items:
        item["sector"] = sectors.get(item["id"])
        item["need_level"] = marker_module.need_level(item["markers"])


def _attach_changes(connection: sqlite3.Connection, items: list[dict]) -> None:
    """Senaste förändringen per bolag från den löpande driften (steg 6), om den finns."""
    try:
        status = {row[0]: (row[1], row[2]) for row in connection.execute(
            "SELECT company_id, change, changed_at FROM company_status WHERE change IS NOT NULL")}
    except sqlite3.OperationalError:
        status = {}  # tabellen skapas av första schemalagda varvet
    for item in items:
        item["change"], item["changed_at"] = status.get(item["id"], (None, None))


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    app = FastAPI(title="Capital Radar", version=__version__)
    static = resources.files("radar") / "static"

    def db() -> sqlite3.Connection:
        return connect(settings.db_path)

    # ---- PIN-inloggning (auth.py): allt utom /health, /login och inloggningssidans egna resurser kräver kaka ----
    key = auth.secret(settings.db_path.parent)
    throttle = auth.Throttle()
    open_paths = ("/health", "/login")

    def local_path(request: Request) -> str:
        path, root = request.url.path, request.scope.get("root_path", "")
        return path[len(root):] if root and path.startswith(root) else path

    def client_id(request: Request) -> str:
        forwarded = request.headers.get("cf-connecting-ip") or request.headers.get("x-forwarded-for", "")
        return (forwarded.split(",")[0].strip() or (request.client.host if request.client else "okänd"))

    @app.middleware("http")
    async def require_pin(request: Request, call_next):
        path = local_path(request)
        if path in open_paths or auth.valid_token(key, request.cookies.get(auth.COOKIE)):
            return await call_next(request)
        if path.startswith("/api/"):
            return JSONResponse({"error": "inloggning krävs"}, status_code=401, headers={"Cache-Control": "no-store"})
        return RedirectResponse(f"{request.scope.get('root_path', '')}/login", status_code=303)

    @app.get("/login", include_in_schema=False)
    def login_page(request: Request):
        if auth.valid_token(key, request.cookies.get(auth.COOKIE)):
            return RedirectResponse(f"{request.scope.get('root_path', '')}/", status_code=303)
        return HTMLResponse(auth.LOGIN_HTML, headers={"Cache-Control": "no-store"})

    @app.post("/login", include_in_schema=False)
    async def login(request: Request):
        who = client_id(request)
        wait = throttle.wait_seconds(who)
        if wait:
            return JSONResponse({"error": f"För många försök. Vänta {wait // 60 + 1} min."}, status_code=429,
                                headers={"Cache-Control": "no-store", "Retry-After": str(wait)})
        try:
            body = await request.json()
            candidate = str(body.get("pin", ""))
        except Exception:  # noqa: BLE001 - trasig förfrågan räknas som ett fel försök
            candidate = ""
        if not auth.check_pin(candidate):
            locked = throttle.fail(who)
            message = "För många försök. Vänta 5 min." if locked else "Fel PIN."
            return JSONResponse({"error": message}, status_code=429 if locked else 401, headers={"Cache-Control": "no-store"})
        throttle.ok(who)
        response = JSONResponse({"ok": True, "next": f"{request.scope.get('root_path', '')}/"}, headers={"Cache-Control": "no-store"})
        response.set_cookie(auth.COOKIE, auth.make_token(key), max_age=auth.SESSION_SECONDS, httponly=True,
                            samesite="lax", secure=request.url.scheme == "https" or
                            request.headers.get("x-forwarded-proto") == "https", path=request.scope.get("root_path") or "/")
        return response

    @app.post("/logout", include_in_schema=False)
    def logout(request: Request):
        response = JSONResponse({"ok": True})
        response.delete_cookie(auth.COOKIE, path=request.scope.get("root_path") or "/")
        return response

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok", "version": __version__}

    @app.get("/api/overview")
    def overview() -> JSONResponse:
        connection = db()
        try:
            items = latest_rows(connection)
            reports = dict(connection.execute("SELECT status, COUNT(*) FROM reports GROUP BY status").fetchall())
            companies = connection.execute("SELECT COUNT(*) FROM companies").fetchone()[0]
        finally:
            connection.close()
        counts: dict[str, int] = {}
        for item in items:
            counts[item["band"]] = counts.get(item["band"], 0) + 1
        return JSONResponse({"companies": companies, "with_result": len(items), "bands": counts,
                             "reports": reports, "flag_text": FLAG_TEXT, "band_text": BAND_TEXT,
                             "sectors": [list(t) for t in sector_module.TAXONOMY],
                             "markers": [list(t) for t in marker_module.MARKERS]},
                            headers={"Cache-Control": "no-store"})

    @app.get("/api/companies")
    def companies() -> JSONResponse:
        connection = db()
        try:
            items = latest_rows(connection)
        finally:
            connection.close()
        items.sort(key=lambda i: (i["runway_today"] is None, i["runway_today"] or 0, i["name"].casefold()))
        return JSONResponse({"items": items}, headers={"Cache-Control": "no-store"})

    @app.get("/api/companies/{company_id}")
    def company(company_id: int) -> JSONResponse:
        connection = db()
        try:
            item = next((i for i in latest_rows(connection) if i["id"] == company_id), None)
            if item is None:
                raise HTTPException(404, "Bolaget saknar beräknad runway")
            report = connection.execute("SELECT pdf_url, page_count FROM reports WHERE document_id=?",
                                        (item["document_id"],)).fetchone()
            result = json.loads(connection.execute(
                "SELECT result_json FROM runway_results WHERE document_id=?", (item["document_id"],)).fetchone()[0])
            facts = [dict(row) for row in connection.execute(
                """SELECT kind, value, currency, period_start, period_end, page, quote FROM facts
                   WHERE extraction_id = (SELECT MAX(id) FROM extractions WHERE document_id=? AND status='ok')
                   ORDER BY kind, period_start""", (item["document_id"],))]
            market = load_market(connection).get(company_id)
            history = load_history(connection).get(company_id, [])
            rates = latest_rates(connection)
        finally:
            connection.close()
        return JSONResponse({**item, "pdf_url": report["pdf_url"], "page_count": report["page_count"],
                             "periods": result.get("periods", []), "facts": facts,
                             "qualification": qualify(item, market, history, rates).to_dict(),
                             "recent_financing": recent_financing(history, date.today().isoformat())[1],
                             "flag_text": {flag: FLAG_TEXT.get(flag, flag) for flag in item["flags"]}},
                            headers={"Cache-Control": "no-store"})

    @app.get("/api/prospects")
    def prospects() -> JSONResponse:
        connection = db()
        try:
            items = latest_rows(connection)
            market, history = load_market(connection), load_history(connection)
            rates = latest_rates(connection)
            reports, authorized = next_report(connection, date.today().isoformat()), latest_authorizations(connection)
        finally:
            connection.close()
        need, out, just_funded, raising, structural = [], [], [], [], []
        for item in items:
            if item["band"] == "structural":
                structural.append(item)  # inte poängsatt: siffrorna är inte tillförlitliga
                continue
            is_raising = item["band"] == "raising" and (item["runway_today"] or 0) < 9
            if item["band"] not in PROSPECT_BANDS and not is_raising:
                continue
            q = qualify(item, market.get(item["id"]), history.get(item["id"], []), rates)
            emissions, recent = recent_financing(history.get(item["id"], []), date.today().isoformat())
            # Bolag med uttalat eller indirekt kapitalbehov (markers.py) får en egen sektion överst.
            # Bolag som nyss tagit in kapital läggs i en egen grupp längst ned (troligen inget nära behov).
            just_raised = any(m["key"] == "recent_raise" for m in item.get("markers") or [])
            target = (raising if is_raising else just_funded if just_raised
                      else need if item.get("need_level") else out)
            target.append(
                {**item, **q.to_dict(), "market_error": (market.get(item["id"]) or {}).get("error"),
                 "emissions_24m": emissions, "recent_financing": recent,
                 "next_report": reports.get(item["id"]), "authorization": authorized.get(item["id"])})
        for group in (need, out, just_funded, raising):
            group.sort(key=lambda i: (-i["score"], i["runway_today"] or 0, i["name"].casefold()))
        structural.sort(key=lambda i: i["name"].casefold())
        return JSONResponse({"need": need, "items": out, "recent": just_funded, "raising": raising, "structural": structural},
                            headers={"Cache-Control": "no-store"})

    @app.get("/api/flow")
    def flow(weeks: int = 12) -> JSONResponse:
        """Gruppfördelning och flyttar vecka för vecka (history.py), för flödesvyn."""
        connection = db()
        try:
            data = history_module.flow(connection, date.today().isoformat(), max(2, min(weeks, 52)))
        finally:
            connection.close()
        return JSONResponse(data, headers={"Cache-Control": "no-store"})

    @app.get("/api/search")
    def search(q: str = "", limit: int = 20) -> JSONResponse:
        connection = db()
        try:
            items = guarantee.search(connection, q, max(1, min(limit, 20)))
        finally:
            connection.close()
        return JSONResponse(items, headers={"Cache-Control": "no-store"})

    @app.get("/api/guarantee/{company_id}")
    def guarantee_view(company_id: int, amount: float = 1_000_000.0) -> JSONResponse:
        amount = min(max(amount, 10_000.0), 1e9)   # garantibelopp i kronor
        connection = db()
        try:
            payload = guarantee.build(connection, company_id, date.today().isoformat(), amount=amount)
        finally:
            connection.close()
        if payload is None:
            raise HTTPException(404, "Bolaget finns inte")
        return JSONResponse(payload, headers={"Cache-Control": "no-store"})

    app.mount("/static", StaticFiles(directory=str(static)), name="static")

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(str(static / "index.html"), headers={"Cache-Control": "no-store"})

    return app
