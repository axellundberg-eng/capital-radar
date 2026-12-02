"""Jämför före/efter i /data/rerun_guar.jsonl: vad blev bättre, vad blev sämre."""
import json
import sys
from collections import Counter

rows = [json.loads(l) for l in open("/data/rerun_guar.jsonl", encoding="utf-8") if l.strip()]
results = Counter(r["result"] for r in rows)
print("resultat", dict(results))


def first(events, key):
    return next((e[key] for e in events if e.get(key) is not None), None)


def mx(events, key):
    vals = [e[key] for e in events if e.get(key) is not None]
    return max(vals) if vals else None


gained = Counter()
regress = []
for r in rows:
    if r["result"] != "ok":
        continue
    b, a = r["before"], r["after"]
    for key in ("guarantee_fee_pct", "guarantors", "issue_price", "subscription_commitments", "advisers",
                "subscription_rate_pct", "guarantee_utilized"):
        if first(b, key) is None and first(a, key) is not None:
            gained[key] += 1
    problems = []
    if not a:
        problems.append("inga händelser kvar")
    if mx(b, "guarantee_amount") and not mx(a, "guarantee_amount"):
        problems.append("garantibeloppet försvann")
    gb, ga = mx(b, "gross_amount"), mx(a, "gross_amount")
    if gb and ga and abs(ga / gb - 1) > 0.25:
        problems.append(f"emissionsbelopp {gb:.0f} -> {ga:.0f}")
    gb, ga = mx(b, "guarantee_amount"), mx(a, "guarantee_amount")
    if gb and ga and abs(ga / gb - 1) > 0.25:
        problems.append(f"garantibelopp {gb:.0f} -> {ga:.0f}")
    tb, ta = {e["type"] for e in b}, {e["type"] for e in a}
    if a and tb and not (tb & ta):
        problems.append(f"typ {sorted(tb)} -> {sorted(ta)}")
    if problems:
        regress.append((r["document_id"], r["title"][:70], problems,
                        [(e["type"], e["gross_amount"], e["guarantee_amount"], e["guarantee_fee_pct"]) for e in b],
                        [(e["type"], e["gross_amount"], e["guarantee_amount"], e["guarantee_fee_pct"]) for e in a]))
ok = results.get("ok", 0)
print("fick värde som saknades:", dict(gained), "av", ok)
print("möjliga försämringar:", len(regress))
for item in regress:
    print(json.dumps(item, ensure_ascii=False))
print("tokens", sum(r.get("tokens", 0) for r in rows))
for r in rows:
    if r["result"] != "ok":
        print("FEL", r["document_id"], r["result"], r.get("error"))
