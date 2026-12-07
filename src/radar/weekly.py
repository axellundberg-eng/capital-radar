"""Veckans bolag för Bergs Securities: prospekt utan annonserad emission, med kontaktuppgifter.

Urval (se minnet om prospektering): runway 3-9 månader från idag, ingen annonserad eller nyss genomförd
emission, inte strukturell förändring. Sorteras på kvalificeringspoängen (qualify.py) och därefter kortast
runway. Bolag som föreslagits de senaste REPEAT_WEEKS veckorna hoppas över, så listan byts ut varje vecka.
Kontaktuppgifter läses ur bolagets senaste pressmeddelanden (stycket "För ytterligare information ...").
"""

from __future__ import annotations

import re
import sqlite3
from datetime import date, timedelta

from .qualify import load_history, load_market, qualify, recent_financing

BANDS = ("3_9",)
REPEAT_WEEKS = 6
MIN_NEED = 10e6               # minst 10 MSEK i kapitalbehov (Bergs affärer 8-80 MSEK)
NEWS_TO_SCAN = 6
CONTACT_CHARS = 600
PICKS_SCHEMA = """
CREATE TABLE IF NOT EXISTS weekly_picks (
    company_id INTEGER NOT NULL, picked_on TEXT NOT NULL, PRIMARY KEY (company_id, picked_on)
);
"""
CONTACT_HEAD = re.compile(
    r"(för (?:ytterligare|mer) information|för frågor|ytterligare information|kontaktperson|kontaktuppgifter"
    r"|for (?:further|more|additional) information|for questions|contacts?:|kontakt:)", re.I)
CONTACT_END = re.compile(
    r"(\bom [A-ZÅÄÖ][\w&.-]+|\babout [A-Z][\w&.-]+|denna information|this information|certified adviser"
    r"|informationen lämnades|the information was submitted|bifogade filer|attachments?\b)", re.I)
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PHONE = re.compile(r"(?:\+\d{2}|0)[\d\s()-]{7,16}\d")


def contact_block(text: str) -> str | None:
    """Kontaktstycket i ett pressmeddelande, eller None. Sista förekomsten väljs (stycket står sist)."""
    text = text or ""
    matches = list(CONTACT_HEAD.finditer(text))
    for match in reversed(matches):
        chunk = text[match.start(): match.start() + CONTACT_CHARS]
        end = CONTACT_END.search(chunk, 20)
        chunk = chunk[: end.start()] if end else chunk
        if EMAIL.search(chunk) or PHONE.search(chunk):
            return " ".join(chunk.split())
    return None


def contacts_from(text: str) -> dict | None:
    block = contact_block(text)
    if not block:
        return None
    phones = []
    for p in PHONE.findall(block):
        p = " ".join(p.split())
        if p not in phones:
            phones.append(p)
    return {"block": block, "emails": list(dict.fromkeys(EMAIL.findall(block))), "phones": phones[:3]}


def recent_picks(connection: sqlite3.Connection, today: str, weeks: int = REPEAT_WEEKS) -> set[int]:
    connection.executescript(PICKS_SCHEMA)
    since = (date.fromisoformat(today[:10]) - timedelta(weeks=weeks)).isoformat()
    return {r[0] for r in connection.execute("SELECT company_id FROM weekly_picks WHERE picked_on >= ?", (since,))}


def record_picks(connection: sqlite3.Connection, ids: list[int], today: str) -> None:
    connection.executescript(PICKS_SCHEMA)
    with connection:
        connection.executemany("INSERT OR IGNORE INTO weekly_picks(company_id, picked_on) VALUES (?, ?)",
                               [(i, today[:10]) for i in ids])


def _contacts(connection: sqlite3.Connection, company_id: int, fetch) -> dict | None:
    rows = connection.execute(
        """SELECT document_id, url, text FROM news WHERE company_id=? AND status != 'twin'
           ORDER BY published_at DESC LIMIT ?""", (company_id, NEWS_TO_SCAN)).fetchall()
    for row in rows:                       # först lagrad text
        found = contacts_from(row["text"] or "")
        if found:
            return {**found, "source": row["url"]}
    for row in rows[:3]:                   # sedan färsk text för de tre senaste
        if not fetch or not row["url"]:
            continue
        try:
            found = contacts_from(fetch(row["url"]))
        except Exception:  # noqa: BLE001 - en sida som inte svarar ska inte stoppa listan
            continue
        if found:
            return {**found, "source": row["url"]}
    return None


def build(connection: sqlite3.Connection, today: str, *, limit: int = 5, fetch=None, record: bool = False) -> dict:
    """Veckans lista: de `limit` bäst lämpade bolagen som inte föreslagits de senaste veckorna."""
    from .fx import latest_rates
    from .web import latest_rows

    items = latest_rows(connection)
    market, history, rates = load_market(connection), load_history(connection), latest_rates(connection)
    skip = recent_picks(connection, today)
    slugs = {r[0]: r[1] for r in connection.execute("SELECT id, mfn_slug FROM companies")}
    pool = []
    for item in items:
        if item.get("band") not in BANDS or "raise_announced" in (item.get("flags") or []):
            continue
        if any(m.get("key") == "recent_raise" for m in item.get("markers") or []):
            continue
        q = qualify(item, market.get(item["id"]), history.get(item["id"], []), rates)
        if q.capital_need is not None and q.capital_need < MIN_NEED:
            continue
        pool.append((item, q))
    pool.sort(key=lambda p: (-p[1].score, p[0].get("runway_today") or 99, p[0]["name"].casefold()))
    fresh = [p for p in pool if p[0]["id"] not in skip]
    picks = []
    for item, q in fresh[:limit]:
        _, recent = recent_financing(history.get(item["id"], []), today)
        slug = slugs.get(item["id"])
        picks.append({
            "id": item["id"], "name": item["name"], "market": item.get("market"), "segment": item.get("segment"),
            "runway_today": item.get("runway_today"), "cash_today": q.cash_today, "monthly_burn": item.get("monthly_burn"),
            # runway på bara kassan och outnyttjad kredit: är kassan slut bygger runway_today på krediten
            "runway_cash_today": item.get("runway_cash_today"), "available_credit": item.get("available_credit"),
            "currency": item.get("currency"), "period_end": item.get("period_end"),
            "capital_need": q.capital_need, "market_cap": q.market_cap, "share_of_market_cap": q.share,
            "score": q.score, "summary": q.summary,
            "checks": [{"label": c.label, "status": c.status, "reason": c.reason} for c in q.checks],
            "markers": [m.get("label") for m in item.get("markers") or [] if m.get("label")],
            "last_financing": recent[0] if recent else None,
            "mfn": f"https://www.mfn.se/all/a/{slug}" if slug else None,
            "radar": f"https://radar.perplexinvest.se/v2/#garanti/{item['id']}",
            "contact": _contacts(connection, item["id"], fetch),
        })
    if record and picks:
        record_picks(connection, [p["id"] for p in picks], today)
    return {"date": today[:10], "pool": len(pool), "skipped_recent": len(pool) - len(fresh), "picks": picks}
