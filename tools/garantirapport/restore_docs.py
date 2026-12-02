"""Återställ händelserna för angivna dokument från säkerhetskopian (texten behålls). Användning: restore_docs.py ID ..."""
import sqlite3
import sys

docs = [int(x) for x in sys.argv[1:]]
live = sqlite3.connect("/data/radar.db", timeout=30)
backup = sqlite3.connect("/data/radar-pre-rerun-20261202.db")
cols = [r[1] for r in live.execute("PRAGMA table_info(financing_events)")]
with live:
    for doc in docs:
        rows = backup.execute(f"SELECT {', '.join(cols)} FROM financing_events WHERE news_document_id=?", (doc,)).fetchall()
        live.execute("DELETE FROM financing_events WHERE news_document_id=?", (doc,))
        live.executemany(f"INSERT INTO financing_events({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", rows)
        if rows:
            live.execute("UPDATE news SET status='financing' WHERE document_id=?", (doc,))
        print(doc, "återställd", len(rows), "händelser")
