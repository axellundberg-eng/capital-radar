"""Laga typer och fält som försvann vid omläsningen, utan att ta bort förbättringar. Användning: merge2.py ID ...

- En företrädes- eller riktad emission som blev "set_off" med samma belopp får tillbaka sin typ.
- En händelsetyp som försvann läggs tillbaka, utom när en ny rad har samma belopp (den räknas som omklassad,
  t.ex. lån -> brygglån), så att inget dubbelräknas.
- Fält som var ifyllda före men saknas efter fylls i på raden av samma typ.
"""
import sqlite3
import sys

FILL = ("guarantee_amount", "guarantors", "issue_price", "subscription_rate_pct", "guarantee_utilized",
        "subscription_commitments", "guarantee_fee_pct", "advisers")
live = sqlite3.connect("/data/radar.db", timeout=30)
live.row_factory = sqlite3.Row
backup = sqlite3.connect("/data/radar-pre-rerun-20261202.db")
backup.row_factory = sqlite3.Row
cols = [r[1] for r in live.execute("PRAGMA table_info(financing_events)") if r[1] != "id"]


def same_amount(a, b):
    return a and b and abs(a - b) / max(a, b) <= 0.02


with live:
    for doc in [int(x) for x in sys.argv[1:]]:
        before = backup.execute("SELECT * FROM financing_events WHERE news_document_id=?", (doc,)).fetchall()
        after = live.execute("SELECT * FROM financing_events WHERE news_document_id=?", (doc,)).fetchall()
        types_before, types_after = {b["type"] for b in before}, {a["type"] for a in after}
        notes = []
        for b in before:
            if b["type"] in types_after:
                continue
            twin = next((a for a in after if same_amount(a["gross_amount"], b["gross_amount"])), None)
            if twin is not None and b["type"] in ("rights_issue", "directed_issue") and twin["type"] == "set_off":
                live.execute("UPDATE financing_events SET type=? WHERE id=?", (b["type"], twin["id"]))
                notes.append(f"set_off -> {b['type']}")
                types_after.add(b["type"])
            elif twin is not None:
                notes.append(f"{b['type']} omklassad till {twin['type']} (behålls)")
            else:
                live.execute(f"INSERT INTO financing_events({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                             [b[c] for c in cols])
                notes.append(f"lade tillbaka {b['type']} {b['gross_amount']}")
                types_after.add(b["type"])
        after = live.execute("SELECT * FROM financing_events WHERE news_document_id=?", (doc,)).fetchall()
        for f in FILL:
            if any(b[f] is not None for b in before) and not any(a[f] is not None for a in after):
                source = next(b for b in before if b[f] is not None)
                target = next((a for a in after if a["type"] == source["type"]), None)
                if target is not None:
                    live.execute(f"UPDATE financing_events SET {f}=? WHERE id=?", (source[f], target["id"]))
                    notes.append(f"fyllde {f}")
        print(doc, "; ".join(notes) or "inget")
