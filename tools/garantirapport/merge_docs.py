"""Behåll den nya extraktionen men fyll i fält som försvann, från säkerhetskopian. Rader av en typ som helt
försvann läggs tillbaka. Användning: merge_docs.py ID ..."""
import sqlite3
import sys

FILL = ("gross_amount", "guarantee_amount", "guarantors", "issue_price", "subscription_rate_pct",
        "guarantee_utilized", "subscription_commitments", "guarantee_fee_pct", "advisers", "shares_issued",
        "shares_before", "net_amount", "exercise_price", "exercise_start", "exercise_end")
live = sqlite3.connect("/data/radar.db", timeout=30)
live.row_factory = sqlite3.Row
backup = sqlite3.connect("/data/radar-pre-rerun-20261202.db")
backup.row_factory = sqlite3.Row
cols = [r[1] for r in live.execute("PRAGMA table_info(financing_events)") if r[1] != "id"]


def closest(row, options):
    def gap(o):
        a, b = row["gross_amount"], o["gross_amount"]
        return abs(a - b) / max(a, b) if a and b else 0.5
    return min(options, key=gap) if options else None


with live:
    for doc in [int(x) for x in sys.argv[1:]]:
        before = backup.execute("SELECT * FROM financing_events WHERE news_document_id=?", (doc,)).fetchall()
        after = live.execute("SELECT * FROM financing_events WHERE news_document_id=?", (doc,)).fetchall()
        changes = []
        for b in before:
            match = closest(b, [a for a in after if a["type"] == b["type"]])
            if match is None:
                live.execute(f"INSERT INTO financing_events({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                             [b[c] for c in cols])
                changes.append(f"lade tillbaka {b['type']}")
                continue
            fill = {f: b[f] for f in FILL if match[f] is None and b[f] is not None}
            if fill:
                live.execute(f"UPDATE financing_events SET {', '.join(f'{f}=?' for f in fill)} WHERE id=?",
                             [*fill.values(), match["id"]])
                changes.append(f"{b['type']}: {', '.join(fill)}")
        print(doc, "; ".join(changes) or "inget att fylla i")
