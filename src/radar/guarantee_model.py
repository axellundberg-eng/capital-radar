"""Lönsamhetsmodell för emissionsgarantier: vad ger en garanti när allt säljs direkt?

Garanten spekulerar inte. Ersättningen är intäkten, och aktier som tilldelas när garantin tas i anspråk
säljs från första handelsdagen, högst 20 % av dagsvolymen (liquidity.py). Modellen räknar därför på tre
saker, alla kalibrerade på radarns egna utfall:

1. Sannolikheten att garantin inte tas i anspråk. Logistisk regression med ridge på de tre faktorer som
   förutsade utfallet bäst i radarns data: garantins andel av emissionen, emissionens storlek mot
   börsvärdet och ersättningen (hög ersättning = marknaden prissätter hög risk). Nivån justeras till de
   senaste tolv månadernas utfall, så att marknadsläget följer med.
2. Hur stor del av garantin som tas i anspråk när den används: radarns historiska fördelning.
3. Vad tilldelade aktier ger: kursen vid utförsäljningen mot teckningskursen i tidigare affärer där
   garantin användes, och om beloppet hinner säljas inom 60 handelsdagar med bolagets omsättning.
   Det som inte hinner säljas räknas med en extra rabatt (det farligaste är att fastna).

Resultatet är förväntad avkastning, risken att fastna och risken för förlust för ett visst belopp,
ett betyg A–E och det största belopp som håller risken att fastna under 10 %.
"""

from __future__ import annotations

import math
import sqlite3
import statistics
from datetime import date, timedelta

from . import liquidity

FEATURES = ("guarantee_share", "size_to_market_cap", "fee_pct")
LABELS = {"guarantee_share": "Garantins andel av emissionen", "size_to_market_cap": "Emissionen mot börsvärdet",
          "fee_pct": "Ersättning"}
RIDGE = 5.0                  # straff på vikterna; få affärer kräver försiktiga vikter
ITERATIONS = 800
STEP = 2.0
RECENT_DAYS = 365            # marknadsläget: utfallen de senaste tolv månaderna
RECENT_PRIOR = 10            # så många affärer väger hela periodens nivå när de senaste månaderna vägs in
EXIT_PRIOR_RATIO = 0.85      # utgångsvärde: kurs vid utförsäljning / teckningskurs när garantin används
EXIT_PRIOR_WEIGHT = 5
EXIT_RATIO_RANGE = (0.05, 3.0)  # orimliga kvoter (fel i datan) räknas inte
UNUSED_FEE_RATIO = 1.0       # ersättningsaktier när garantin inte används säljs runt teckningskursen
ILLIQUID_HAIRCUT = 0.30      # rabatt på det som inte hinner säljas inom MAX_EXIT_DAYS
STUCK_LIMIT = 0.10           # största rekommenderade belopp: högst så stor risk att fastna
TREND_DAYS = 20
DEFAULT_AMOUNT = 1_000_000.0
GRADES = ((8.0, 0.05, "A"), (5.0, 0.10, "B"), (2.0, 0.20, "C"), (-2.0, 0.40, "D"))
UNKNOWN_STUCK = 0.20         # risk att fastna som antas när omsättning saknas (stänger A och B)

_CACHE: dict = {}


def _sigmoid(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, x))))


def _logit(p: float) -> float:
    p = min(max(p, 1e-4), 1 - 1e-4)
    return math.log(p / (1 - p))


# --- Faktorer per affär ---------------------------------------------------------------------------

def deal_features(group: list[dict], rows: list[dict], points: list[dict], *,
                  market_cap: float | None = None, cap_date: str | None = None) -> dict:
    """Villkor och faktorer för en garantiaffär. market_cap/cap_date (börsvärde vid en viss dag) används bara
    när antalet aktier före emissionen saknas, och bara för pågående affärer (annars blir det efterhandskunskap)."""
    terms = liquidity.deal_terms(group, rows)
    main = [r for r in group if r["type"] != "set_off"]
    start = liquidity._day(terms["date"])
    end = liquidity._day(group[-1]["event_date"]) + timedelta(days=liquidity.OUTCOME_WINDOW_DAYS)
    window = [r for r in rows if (d := liquidity._day(r.get("event_date"))) and start <= d <= end]
    gross = liquidity._max(main, "gross_amount")
    commitments = liquidity._max(group, "subscription_commitments")
    shares_before = liquidity._first(group, "shares_before") or liquidity._first(window, "shares_before")
    pre = liquidity.close_before(points, terms["date"])
    cap = shares_before * pre if shares_before and pre else None
    if cap is None and market_cap and pre and cap_date:
        at_cap = liquidity.close_before(points, (liquidity._day(cap_date) + timedelta(days=1)).isoformat())
        cap = market_cap / at_cap * pre if at_cap else None
    before = [p for p in points if p["date"] < terms["date"]]
    trend = pre / before[-TREND_DAYS - 1]["close"] - 1 if pre and len(before) > TREND_DAYS else None
    guarantee = terms["guarantee_amount"]
    return {
        "terms": terms, "gross": gross, "market_cap_before": cap, "close_before": pre,
        "guarantee_share": min(1.2, guarantee / gross) if guarantee and gross else None,
        "size_to_market_cap": min(2.0, gross / cap) if gross and cap else None,
        "fee_pct": terms["fee_pct"],
        "commitment_share": min(1.0, commitments / gross) if commitments and gross else (0.0 if gross else None),
        "units": any("unit" in (r.get("quote") or "").lower() for r in window),
        "trend_20d": trend,
    }


def _daily_by_company(connection: sqlite3.Connection) -> dict[int, list[dict]]:
    daily: dict[int, list[dict]] = {}
    for company_id, day, close, volume in connection.execute(
            "SELECT company_id, day, close, volume FROM market_daily ORDER BY company_id, day"):
        daily.setdefault(company_id, []).append({"date": day, "close": close, "volume": volume})
    return daily


def observations(connection: sqlite3.Connection, history: dict[int, list[dict]] | None = None) -> list[dict]:
    """Alla garantiaffärer med känt utfall: faktorer, om garantin användes, hur mycket och vad aktierna gav."""
    if history is None:
        from .qualify import load_history
        history = load_history(connection)
    names = {r[0]: r[1] for r in connection.execute("SELECT id, name FROM companies")}
    daily = _daily_by_company(connection)
    result = []
    for company_id, rows in history.items():
        points = daily.get(company_id, [])
        for group in liquidity._groups(rows):
            features = deal_features(group, rows, points)
            terms = features["terms"]
            if terms["utilized_share"] is None:
                continue
            exit_ratio = None
            if terms["utilized_share"] > 0:
                ret = liquidity.deal_return(terms, points)
                sim = ret["exit"]
                if sim and sim["shares"] and terms["issue_price"]:
                    ratio = (sim["proceeds"] + sim["remaining_value"]) / sim["shares"] / terms["issue_price"]
                    exit_ratio = ratio if EXIT_RATIO_RANGE[0] <= ratio <= EXIT_RATIO_RANGE[1] else None
            result.append({"company_id": company_id, "company": names.get(company_id, ""), "date": terms["date"],
                           **{k: features[k] for k in FEATURES},
                           "commitment_share": features["commitment_share"], "units": features["units"],
                           "trend_20d": features["trend_20d"], "utilized": terms["utilized_share"],
                           "utilized_estimated": terms["utilized_estimated"],
                           "unused": terms["utilized_share"] == 0, "exit_ratio": exit_ratio})
    result.sort(key=lambda o: o["date"])
    return result


# --- Kalibrering ----------------------------------------------------------------------------------

def _stats(obs: list[dict]) -> dict[str, tuple[float, float]]:
    stats = {}
    for key in FEATURES:
        values = [o[key] for o in obs if o.get(key) is not None]
        mean = statistics.fmean(values) if values else 0.0
        sd = statistics.pstdev(values) if len(values) > 1 else 0.0
        stats[key] = (mean, sd or 1.0)
    return stats


def _z(item: dict, stats: dict) -> list[float]:
    """Standardiserade faktorer; saknas en faktor räknas den som genomsnittlig (neutral)."""
    return [((item[k] if item.get(k) is not None else stats[k][0]) - stats[k][0]) / stats[k][1] for k in FEATURES]


def _fit_weights(obs: list[dict], stats: dict, ridge: float = RIDGE) -> list[float]:
    X = [_z(o, stats) for o in obs]
    y = [1.0 if o["unused"] else 0.0 for o in obs]
    n = max(1, len(obs))
    w = [_logit(sum(y) / n) if obs else 0.0] + [0.0] * len(FEATURES)
    for _ in range(ITERATIONS):
        grad = [0.0] * len(w)
        for xi, yi in zip(X, y):
            err = _sigmoid(w[0] + sum(a * b for a, b in zip(w[1:], xi))) - yi
            grad[0] += err
            for j, v in enumerate(xi, 1):
                grad[j] += err * v
        for j in range(1, len(w)):
            grad[j] += ridge * w[j]
        w = [wj - STEP * gj / n for wj, gj in zip(w, grad)]
    return w


def _score(weights: list[float], stats: dict, item: dict) -> float:
    return weights[0] + sum(a * b for a, b in zip(weights[1:], _z(item, stats)))


def fit(obs: list[dict], today: str | None = None) -> dict:
    """Kalibrerad modell. Nivån sätts så att snittet för de senaste tolv månadernas affärer motsvarar deras
    utfall (vägt mot hela periodens nivå med RECENT_PRIOR affärer)."""
    today = today or date.today().isoformat()
    stats = _stats(obs)
    weights = _fit_weights(obs, stats)
    rate_all = sum(o["unused"] for o in obs) / len(obs) if obs else None
    since = (date.fromisoformat(today[:10]) - timedelta(days=RECENT_DAYS)).isoformat()
    recent = [o for o in obs if o["date"] >= since]
    offset = 0.0
    rate_recent = sum(o["unused"] for o in recent) / len(recent) if recent else None
    if recent and rate_all is not None:
        target = (sum(o["unused"] for o in recent) + RECENT_PRIOR * rate_all) / (len(recent) + RECENT_PRIOR)
        low, high = -6.0, 6.0
        for _ in range(60):
            mid = (low + high) / 2
            mean = statistics.fmean(_sigmoid(_score(weights, stats, o) + mid) for o in recent)
            low, high = (mid, high) if mean < target else (low, mid)
        offset = (low + high) / 2
    used = sorted(o["utilized"] for o in obs if o["utilized"] > 0)
    ratios = [o["exit_ratio"] for o in obs if o["exit_ratio"] is not None]
    exit_median = statistics.median(ratios) if ratios else None
    # spridningen behålls: de faktiska kvoterna plus utgångsvärdet som EXIT_PRIOR_WEIGHT extra affärer
    exit_ratios = sorted(ratios + [EXIT_PRIOR_RATIO] * EXIT_PRIOR_WEIGHT)
    exit_ratio = statistics.fmean(exit_ratios)
    return {"weights": weights, "stats": stats, "offset": offset, "n": len(obs), "n_recent": len(recent),
            "unused_rate_all": rate_all, "unused_rate_recent": rate_recent, "utilization_when_used": used,
            "exit_ratio": exit_ratio, "exit_ratios": exit_ratios, "exit_ratio_median": exit_median,
            "n_exit": len(ratios), "fitted_on": today[:10]}


def leave_one_out(obs: list[dict]) -> dict:
    """Träffsäkerhet utan efterhandskunskap: Brier-poäng för modellen mot att alltid gissa andelen i övriga."""
    model_sum = base_sum = 0.0
    for i, item in enumerate(obs):
        rest = obs[:i] + obs[i + 1:]
        stats = _stats(rest)
        weights = _fit_weights(rest, stats)
        y = 1.0 if item["unused"] else 0.0
        model_sum += (_sigmoid(_score(weights, stats, item)) - y) ** 2
        base_sum += (sum(o["unused"] for o in rest) / len(rest) - y) ** 2
    n = max(1, len(obs))
    return {"n": len(obs), "brier_model": round(model_sum / n, 4), "brier_base": round(base_sum / n, 4),
            "improvement_pct": round(100 * (1 - model_sum / base_sum), 1) if base_sum else None}


def calibrated(connection: sqlite3.Connection, today: str | None = None,
               history: dict[int, list[dict]] | None = None) -> dict:
    """Modellen kalibrerad på databasen, sparad tills händelser, rättelser eller dagsdata ändras."""
    today = (today or date.today().isoformat())[:10]
    path = next((row[2] for row in connection.execute("PRAGMA database_list") if row[1] == "main"), "")
    key = (path, today,
           tuple(connection.execute("SELECT COUNT(*), MAX(created_at) FROM financing_events").fetchone()),
           tuple(connection.execute("SELECT COUNT(*), MAX(created_at) FROM corrections").fetchone()),
           tuple(connection.execute("SELECT COUNT(*), MAX(day) FROM market_daily").fetchone()))
    if key not in _CACHE:
        model = fit(observations(connection, history), today)
        _CACHE.clear()
        _CACHE[key] = model
    return _CACHE[key]


# --- Förutsägelse ---------------------------------------------------------------------------------

def p_unused(model: dict, item: dict) -> float:
    return _sigmoid(_score(model["weights"], model["stats"], item) + model["offset"])


def drivers(model: dict, item: dict) -> list[dict]:
    """Hur varje faktor flyttar sannolikheten, största först (positivt = större chans att slippa köpa)."""
    out = []
    for key, z, weight in zip(FEATURES, _z(item, model["stats"]), model["weights"][1:]):
        out.append({"feature": key, "label": LABELS[key], "value": item.get(key),
                    "typical": round(model["stats"][key][0], 3), "effect": round(weight * z, 3)})
    return sorted(out, key=lambda d: -abs(d["effect"]))


def _scenario(used: float, amount: float, fee: float, fee_in_shares: bool, ratio: float,
              sell_per_day: float | None) -> tuple[float, bool | None]:
    """(resultat i andel av beloppet, fastnade) när andelen `used` av garantin tas i anspråk."""
    cash = 0.0 if fee_in_shares else amount * fee / 100
    at_price = amount * used + (amount * fee / 100 if fee_in_shares else 0.0)
    if at_price <= 0:
        return cash / amount, False
    value = at_price * (ratio if used > 0 else UNUSED_FEE_RATIO)
    if sell_per_day is None:
        return (value + cash - amount * used) / amount, None
    sold = min(value, sell_per_day * liquidity.MAX_EXIT_DAYS)
    rest = value - sold
    return (sold + rest * (1 - ILLIQUID_HAIRCUT) + cash - amount * used) / amount, rest > 1e-6


def _distribution(model: dict, p0: float, amount: float, fee: float, fee_in_shares: bool,
                  sell_per_day: float | None) -> list[tuple[float, float, bool | None]]:
    """[(vikt, resultat, fastnade)]: garantin används inte, eller varje historisk andel som tas i anspråk
    kombinerad med varje historisk kvot mellan kursen vid utförsäljningen och teckningskursen."""
    used = model["utilization_when_used"] or [1.0]
    ratios = model.get("exit_ratios") or [model["exit_ratio"]]
    weight = (1 - p0) / (len(used) * len(ratios))
    rows = [(p0, *_scenario(0.0, amount, fee, fee_in_shares, model["exit_ratio"], sell_per_day))]
    rows += [(weight, *_scenario(u, amount, fee, fee_in_shares, r, sell_per_day)) for u in used for r in ratios]
    return rows


def _stuck_probability(rows) -> float | None:
    if any(stuck is None for _, _, stuck in rows):
        return None
    return sum(w for w, _, stuck in rows if stuck)


def grade(expected_pct: float | None, p_stuck: float | None) -> str | None:
    if expected_pct is None:
        return None
    stuck = UNKNOWN_STUCK if p_stuck is None else p_stuck
    for min_return, max_stuck, letter in GRADES:
        if expected_pct >= min_return and stuck <= max_stuck:
            return letter
    return "E"


def _quantile(rows, q: float) -> float:
    total = 0.0
    for w, r, _ in sorted(rows, key=lambda x: x[1]):
        total += w
        if total >= q - 1e-12:
            return r
    return rows[-1][1]


def predict(model: dict, item: dict, *, amount: float = DEFAULT_AMOUNT, turnover_per_day: float | None = None,
            fee_in_shares: bool = False, price_factor: float = 1.0) -> dict:
    """Förväntat utfall för en garanti på `amount` med faktorerna i `item` (FEATURES).

    price_factor: kursen vid utförsäljningen mot dagens kurs. Antalet sålda aktier per dag följer volymen,
    så en lägre kurs ger färre kronor per dag än dagens omsättning."""
    p0 = p_unused(model, item)
    fee = item.get("fee_pct")
    sell_per_day = liquidity.SELL_SHARE * turnover_per_day * price_factor if turnover_per_day else None
    out = {"amount": amount, "p_unused": round(p0, 3), "drivers": drivers(model, item),
           "expected_return_pct": None, "expected_result": None, "p_stuck": None, "p_loss": None,
           "result_if_unused_pct": None, "median_if_used_pct": None, "worst_decile_pct": None,
           "days_if_fully_used": None, "max_amount": None, "grade": None, "missing": None}
    if sell_per_day:
        full = amount * (1 + (fee / 100 if fee_in_shares and fee else 0)) * model["exit_ratio"]
        out["days_if_fully_used"] = round(full / sell_per_day, 1)
    if fee is None:
        out["missing"] = "ersättningen saknas"
        return out
    rows = _distribution(model, p0, amount, fee, fee_in_shares, sell_per_day)
    expected = sum(w * r for w, r, _ in rows)
    used_rows = rows[1:]
    used_results = sorted(r for _, r, _ in used_rows)
    p_stuck = _stuck_probability(rows)
    out.update(expected_return_pct=round(100 * expected, 1), expected_result=round(expected * amount),
               p_stuck=None if p_stuck is None else round(p_stuck, 3),
               p_loss=round(sum(w for w, r, _ in rows if r < 0), 3),
               result_if_unused_pct=round(100 * rows[0][1], 1),
               median_if_used_pct=round(100 * statistics.median(used_results), 1) if used_results else None,
               worst_decile_pct=round(100 * _quantile(rows, 0.10), 1),
               grade=grade(100 * expected, p_stuck))
    if sell_per_day:
        out["max_amount"] = max_amount(model, p0, fee, fee_in_shares, sell_per_day)
    return out


def max_amount(model: dict, p0: float, fee: float, fee_in_shares: bool, sell_per_day: float,
               limit: float = STUCK_LIMIT) -> float | None:
    """Största belopp där risken att fastna är högst `limit` (risken växer med beloppet)."""
    def stuck(amount):
        return _stuck_probability(_distribution(model, p0, amount, fee, fee_in_shares, sell_per_day)) or 0.0
    low, high = 0.0, 1e9
    if stuck(10_000.0) > limit:
        return 0.0
    for _ in range(60):
        mid = (low + high) / 2
        low, high = (mid, high) if stuck(mid) <= limit else (low, mid)
    return round(low, -4)


def company_block(connection: sqlite3.Connection, company_id: int, history: list[dict], points: list[dict],
                  turnover_per_day: float | None, *, amount: float = DEFAULT_AMOUNT, today: str | None = None,
                  all_history: dict[int, list[dict]] | None = None) -> dict | None:
    """Modellen för bolagets senaste garantiaffär (pågående eller avgjord), eller None utan garanti."""
    groups = liquidity._groups(history)
    if not groups:
        return None
    cap_row = connection.execute("SELECT market_cap, fetched_at FROM market_data WHERE company_id=?",
                                 (company_id,)).fetchone()
    terms = liquidity.deal_terms(groups[-1], history)
    is_open = terms["utilized_share"] is None
    features = deal_features(groups[-1], history, points,
                             market_cap=cap_row[0] if cap_row and is_open else None,
                             cap_date=(cap_row[1] or "")[:10] if cap_row and is_open else None)
    model = calibrated(connection, today, all_history)
    last = points[-1] if points else None
    price = terms["issue_price"]
    factor = min(1.0, model["exit_ratio"] * price / last["close"]) if last and price and last["close"] else 1.0
    prediction = predict(model, features, amount=amount, turnover_per_day=turnover_per_day,
                         fee_in_shares=terms["fee_in_shares"], price_factor=factor)
    buffer = (last["close"] / price - 1) if last and price and last["date"] >= terms["date"] else None
    return {
        "deal": {"date": terms["date"], "status": "open" if is_open else "decided", "currency": terms["currency"],
                 "gross_amount": features["gross"], "guarantee_amount": terms["guarantee_amount"],
                 "fee_pct": terms["fee_pct"], "fee_in_shares": terms["fee_in_shares"], "issue_price": price,
                 "guarantors": terms["guarantors"], "subscription_rate_pct": terms["subscription_rate_pct"],
                 "utilized_share": terms["utilized_share"]},
        "features": {k: (None if features[k] is None else round(features[k], 3)) for k in FEATURES},
        "signals": {"commitment_share": features["commitment_share"], "units": features["units"],
                    "trend_20d": None if features["trend_20d"] is None else round(features["trend_20d"], 3),
                    "market_cap_before": features["market_cap_before"],
                    "latest_close": last["close"] if last else None, "latest_date": last["date"] if last else None,
                    "price_vs_issue_pct": None if buffer is None else round(100 * buffer, 1)},
        "prediction": prediction,
        "model": {"n": model["n"], "n_recent": model["n_recent"], "fitted_on": model["fitted_on"],
                  "unused_rate_all": model["unused_rate_all"], "unused_rate_recent": model["unused_rate_recent"],
                  "exit_ratio": round(model["exit_ratio"], 3), "n_exit": model["n_exit"],
                  "illiquid_haircut": ILLIQUID_HAIRCUT, "price_factor": round(factor, 3), "stuck_limit": STUCK_LIMIT,
                  "max_exit_days": liquidity.MAX_EXIT_DAYS, "sell_share_pct": round(liquidity.SELL_SHARE * 100)},
    }
