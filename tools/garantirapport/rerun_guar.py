"""Läs om garantinyheter som kapades vid 12 000 tecken (ersättningen saknas). Kan köras om: klara dokument hoppas över.

Hämtar texten igen (40 000 tecken), kör samma extraktion som radarn och sparar före/efter per dokument i
/data/rerun_guar.jsonl. Misslyckas hämtningen behålls den gamla texten och händelserna orörda.
"""
import json
import sys
import time
from pathlib import Path

from radar import db, news
from radar.__main__ import _client
from radar.fetch import fetch_text
from radar.financing import ask, build_message
from radar.settings import Settings

LOG = Path("/data/rerun_guar.jsonl")
FIELDS = ("type", "status", "gross_amount", "guarantee_amount", "guarantee_fee_pct", "guarantors", "issue_price",
          "subscription_rate_pct", "guarantee_utilized", "subscription_commitments", "advisers")

settings = Settings.from_env()
connection = db.connect(settings.db_path)
client = _client(settings)
if client is None:
    sys.exit("modellnyckel saknas")

ids = [r[0] for r in connection.execute(
    """SELECT DISTINCT n.document_id FROM news n JOIN financing_events f ON f.news_document_id = n.document_id
       WHERE n.status = 'financing' AND length(n.text) >= 11990 AND f.guarantee_amount IS NOT NULL
         AND f.guarantee_fee_pct IS NULL
         AND n.document_id NOT IN (SELECT f2.news_document_id FROM corrections k
                                   JOIN financing_events f2 ON f2.id = k.event_id
                                   WHERE k.target = 'event' AND k.reverted_at IS NULL)
       ORDER BY n.published_at DESC""")]
WORKER, COUNT = (int(sys.argv[1]), int(sys.argv[2])) if len(sys.argv) > 2 else (0, 1)


def done_ids():
    if not LOG.exists():
        return set()
    return {json.loads(line)["document_id"] for line in LOG.read_text().splitlines() if line.strip()}


done = done_ids()
todo = [d for i, d in enumerate(ids) if i % COUNT == WORKER and d not in done]
print(f"arbetare {WORKER}/{COUNT}: kandidater {len(ids)}, klara {len(done)}, kvar {len(todo)}", flush=True)


def events(doc):
    cols = ", ".join(FIELDS)
    return [dict(zip(FIELDS, r)) for r in connection.execute(
        f"SELECT {cols} FROM financing_events WHERE news_document_id=? ORDER BY id", (doc,))]


tokens_total = 0
for n, doc in enumerate(todo, 1):
    if doc in done_ids():
        continue
    item = connection.execute("SELECT * FROM news WHERE document_id=?", (doc,)).fetchone()
    record = {"document_id": doc, "title": item["title"], "before": events(doc)}
    try:
        text = fetch_text(item["url"], timeout=min(settings.http_timeout, 60.0), user_agent=settings.user_agent)
    except Exception as error:  # noqa: BLE001 - logga och gå vidare, gammal text behålls
        record.update(result="fetch_failed", error=str(error)[:300])
    else:
        news._set(connection, doc, text=text)
        try:
            found, usage = ask(client, build_message(item["title"], item["published_at"], text), item["published_at"])
        except Exception as error:  # noqa: BLE001
            record.update(result="ask_failed", error=str(error)[:300], text_len=len(text))
            if news.out_of_credit(error):
                LOG.open("a").write(json.dumps(record, ensure_ascii=False) + "\n")
                print("modellens saldo är slut, avbryter", flush=True)
                break
        else:
            tokens = usage["prompt_tokens"] + usage["completion_tokens"]
            tokens_total += tokens
            item = connection.execute("SELECT * FROM news WHERE document_id=?", (doc,)).fetchone()
            status = news._store(connection, item, found, tokens)
            record.update(result="ok", status=status, tokens=tokens, text_len=len(text), after=events(doc))
    LOG.open("a").write(json.dumps(record, ensure_ascii=False) + "\n")
    print(f"{n}/{len(todo)} {doc} {record['result']} tokens={tokens_total}", flush=True)
    time.sleep(1.0)
print("klart", flush=True)
