"""Relationer till rådgivare och emissionsinstitut ur bolagens egna texter (inga AI-anrop).

Parterna (PARTIES) är de aktörer vars kunder är intressanta kontakter: Bergs Securities, Eminova Fondkommission och
Erik Penser Bank (tidigare relation). För varje bolag letar vi i sparade pressmeddelanden, rapportsidor och
finansieringshändelsernas rådgivarfält efter en träff där parten nämns tillsammans med en roll:

- `ca`: Certified Adviser ("Certified Adviser är Bergs Securities", "har tagit över som Certified Adviser").
- `deal`: rådgivare eller emissionsinstitut i en affär (emissionsinstitut, issuing agent, bookrunner, finansiell rådgivare).

Träffar där parten bara är motpart (t.ex. en kvittningsemission till parten) ger ingen relation. Avslutade
CA-uppdrag ("avslutar avtalet", "upphör") räknas inte som CA. Tabellen byggs om helt vid varje körning.
"""

from __future__ import annotations

import re
import sqlite3
from datetime import date, datetime, timedelta, timezone

# nyckel: (visningsnamn, sökmönster, markörnyckel, etikett)
PARTIES = {
    "bergs": ("Bergs Securities", r"Bergs\s+Securities", "Bergs"),
    "eminova": ("Eminova Fondkommission", r"Eminova(?:\s+Fondkommission)?", "Eminova"),
    "penser": ("Erik Penser Bank", r"(?:Erik\s+Penser\s+Bank|Penser\s+Bank|Erik\s+Penser)", "Erik Penser Bank"),
}
CA = re.compile(r"certified\s+advis[eo]r", re.I)
ROLE = re.compile(r"emissionsinstitut|issuing\s+agent|bookrunner|book-runner|sole\s+manager|joint\s+lead|lead\s+manager"
                  r"|finansiell\w*\s+rådgivare|financial\s+advis[eo]r|rådgivare|advis[eo]r", re.I)
ENDED = re.compile(r"avslut\w+|upphör\w*|sagt\s+upp|terminat\w+|ceas\w+|resign\w*|byter\s+certified|ersätt\w+", re.I)
WINDOW = 110
DAYS = 540
QUOTE_CHARS = 260


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def classify(text: str, party: str) -> tuple[str, str] | None:
    """('ca'|'deal', citat) för partens bästa träff i texten, annars None."""
    pattern = re.compile(PARTIES[party][1], re.I)
    flat = " ".join((text or "").split())
    best: tuple[str, str] | None = None
    for match in pattern.finditer(flat):
        context = flat[max(0, match.start() - WINDOW): match.end() + WINDOW]
        quote = context[:QUOTE_CHARS]
        if CA.search(context):
            if ENDED.search(flat[max(0, match.start() - 60): match.end() + 80]):
                continue    # avslutat uppdrag
            return "ca", quote
        if ROLE.search(context) and best is None:
            best = ("deal", quote)
    return best


def run(connection: sqlite3.Connection, *, today: str | None = None) -> dict[str, int]:
    """Bygg om `party_relations` ur nyheter, rapportsidor och rådgivarfält de senaste DAYS dagarna."""
    day = date.fromisoformat((today or date.today().isoformat())[:10])
    cutoff = (day - timedelta(days=DAYS)).isoformat()
    found: dict[tuple[int, str], tuple[str, str, str, str, str | None]] = {}   # (bolag, part) -> relation

    def keep(company_id: int, party: str, kind: str, quote: str, published: str, url: str | None) -> None:
        key = (company_id, party)
        old = found.get(key)
        if old is None or (kind == "ca" and old[0] != "ca") or (kind == old[0] and published > old[2]):
            found[key] = (kind, quote, published, party, url)

    probes = " OR ".join(f"{col} LIKE '%{word}%'" for col in ("text",) for word in ("Bergs", "Eminova", "Penser"))
    for row in connection.execute(
            f"SELECT company_id, substr(published_at,1,10) d, url, text FROM news WHERE text IS NOT NULL "
            f"AND substr(published_at,1,10) >= ? AND ({probes})", (cutoff,)):
        for party in PARTIES:
            hit = classify(row["text"], party)
            if hit:
                keep(row["company_id"], party, hit[0], hit[1], row["d"], row["url"])
    for row in connection.execute(
            f"""SELECT r.company_id, substr(r.published_at,1,10) d, r.pdf_url url, p.text FROM report_pages p
                JOIN reports r ON r.document_id = p.document_id WHERE substr(r.published_at,1,10) >= ?
                AND ({probes.replace('text', 'p.text')})""", (cutoff,)):
        for party in PARTIES:
            hit = classify(row["text"], party)
            if hit:
                keep(row["company_id"], party, hit[0], hit[1], row["d"], row["url"])
    for row in connection.execute(
            "SELECT company_id, substr(event_date,1,10) d, advisers FROM financing_events WHERE advisers IS NOT NULL "
            "AND substr(event_date,1,10) >= ?", (cutoff,)):
        for party in PARTIES:
            if re.search(PARTIES[party][1], row["advisers"], re.I):
                keep(row["company_id"], party, "deal", row["advisers"][:QUOTE_CHARS], row["d"], None)
    with connection:
        connection.execute("DELETE FROM party_relations")
        connection.executemany(
            "INSERT INTO party_relations(company_id, party, kind, quote, published_at, url, created_at) VALUES (?,?,?,?,?,?,?)",
            [(cid, party, v[0], v[1], v[2], v[4], _now()) for (cid, party), v in found.items()])
    counts = {"relations": len(found)}
    for party in PARTIES:
        counts[party] = sum(1 for (_c, p) in found if p == party)
        counts[f"{party}_ca"] = sum(1 for (_c, p), v in found.items() if p == party and v[0] == "ca")
    return counts


def load(connection: sqlite3.Connection) -> dict[int, list[dict]]:
    """Per bolag: relationer [{party, kind, quote, published_at, url}], Bergs först."""
    try:
        rows = connection.execute("SELECT * FROM party_relations").fetchall()
    except sqlite3.OperationalError:
        return {}
    order = list(PARTIES)
    result: dict[int, list[dict]] = {}
    for row in sorted(rows, key=lambda r: (order.index(r["party"]) if r["party"] in order else 9)):
        result.setdefault(row["company_id"], []).append(
            {k: row[k] for k in ("party", "kind", "quote", "published_at", "url")})
    return result


ROLE_LABEL = {"ca": "CA", "deal": "affär"}


def listing(connection: sqlite3.Connection, party: str = "bergs", max_runway: float | None = None,
            only_ca: bool = False) -> list[dict]:
    """Bolag med relation till parten, med runway, grupp och markörer; kortast runway först.

    Används av kommandot `radar relations` (för att plocka fram Bergs-bolag i chatten) och kan filtrera på
    runway och på att parten är Certified Adviser."""
    from . import markers, web   # sent import: web och markers importerar relations

    rows = web.latest_rows(connection)
    related = load(connection)
    out = []
    for item in rows:
        rel = next((r for r in related.get(item["id"], []) if r["party"] == party), None)
        if not rel or (only_ca and rel["kind"] != "ca"):
            continue
        runway = item.get("runway_today")
        if max_runway is not None and (runway is None or runway > max_runway):
            continue
        out.append({"id": item["id"], "name": item["name"], "relation": ROLE_LABEL.get(rel["kind"], rel["kind"]),
                    "since": rel.get("published_at"), "band": item["band"], "runway": runway,
                    "cash_msek": round((item.get("cash_today") or 0) / 1e6, 1),
                    "markers": [m["label"] for m in item.get("markers", []) if m["tier"] in ("capital", "half")],
                    "quote": rel.get("quote")})
    out.sort(key=lambda r: (r["runway"] is None, r["runway"] if r["runway"] is not None else 0, r["name"].casefold()))
    return out
