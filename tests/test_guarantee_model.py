"""Lönsamhetsmodellen för garantier (guarantee_model.py), utan nätverk."""

from __future__ import annotations

import pytest

from radar import guarantee_model as gm


def obs(unused, guarantee_share=0.7, size=0.5, fee=12.0, used=None, ratio=None, day="2026-06-01"):
    return {"date": day, "guarantee_share": guarantee_share, "size_to_market_cap": size, "fee_pct": fee,
            "unused": unused, "utilized": 0.0 if unused else (used if used is not None else 0.6),
            "exit_ratio": ratio}


def sample():
    # små emissioner slipper oftare garantin, stora mot börsvärdet tar den i anspråk
    good = [obs(True, size=0.2, fee=10.0) for _ in range(12)] + [obs(False, size=0.2, fee=10.0) for _ in range(4)]
    bad = [obs(False, size=1.2, fee=16.0, ratio=0.8) for _ in range(12)] + [obs(True, size=1.2, fee=16.0) for _ in range(3)]
    return good + bad


def test_small_issue_has_higher_chance_of_no_utilization():
    model = gm.fit(sample(), "2026-12-01")
    small = gm.p_unused(model, {"guarantee_share": 0.7, "size_to_market_cap": 0.2, "fee_pct": 10.0})
    large = gm.p_unused(model, {"guarantee_share": 0.7, "size_to_market_cap": 1.2, "fee_pct": 16.0})
    assert small > 0.5 > large


def test_missing_factor_counts_as_typical():
    model = gm.fit(sample(), "2026-12-01")
    typical = {k: model["stats"][k][0] for k in gm.FEATURES}
    assert gm.p_unused(model, {"guarantee_share": None, "size_to_market_cap": None, "fee_pct": None}) == \
        pytest.approx(gm.p_unused(model, typical))


def test_recent_level_follows_the_last_twelve_months():
    old = [obs(True, day="2025-01-01") for _ in range(30)]
    recent = [obs(False, used=0.5, day="2026-10-01") for _ in range(30)]
    model = gm.fit(old + recent, "2026-12-01")
    assert model["unused_rate_recent"] == 0.0
    # nivån dras mot de senaste månaderna (vägt mot hela periodens 50 % med tio affärer)
    assert gm.p_unused(model, obs(True)) == pytest.approx(10 * 0.5 / 40, abs=0.02)


def test_cash_fee_without_utilization_is_the_fee():
    model = gm.fit(sample(), "2026-12-01")
    model = {**model, "offset": 50.0}        # garantin används säkert inte
    p = gm.predict(model, {"guarantee_share": 0.7, "size_to_market_cap": 0.5, "fee_pct": 12.0},
                   amount=1e6, turnover_per_day=1e6)
    assert p["expected_return_pct"] == pytest.approx(12.0, abs=0.1)
    assert p["p_stuck"] == pytest.approx(0.0, abs=1e-6) and p["grade"] == "A"


def test_illiquid_stock_gets_stuck_and_a_low_grade():
    model = {**gm.fit(sample(), "2026-12-01"), "offset": -50.0, "utilization_when_used": [1.0]}  # hela garantin
    p = gm.predict(model, {"guarantee_share": 0.7, "size_to_market_cap": 0.5, "fee_pct": 12.0},
                   amount=1.5e6, turnover_per_day=86_000, price_factor=0.6)
    assert p["p_stuck"] > 0.5 and p["grade"] in ("D", "E")
    assert p["max_amount"] < 1.5e6


def test_max_amount_keeps_stuck_risk_under_the_limit():
    model = gm.fit(sample(), "2026-12-01")
    item = {"guarantee_share": 0.7, "size_to_market_cap": 0.5, "fee_pct": 12.0}
    p = gm.predict(model, item, amount=1e6, turnover_per_day=500_000)
    again = gm.predict(model, item, amount=p["max_amount"], turnover_per_day=500_000)
    assert again["p_stuck"] <= gm.STUCK_LIMIT


def test_missing_fee_gives_reason():
    model = gm.fit(sample(), "2026-12-01")
    p = gm.predict(model, {"guarantee_share": 0.7, "size_to_market_cap": 0.5, "fee_pct": None})
    assert p["expected_return_pct"] is None and p["missing"] == "ersättningen saknas"


def test_grade_thresholds():
    assert gm.grade(9.0, 0.02) == "A"
    assert gm.grade(9.0, 0.15) == "C"
    assert gm.grade(1.0, 0.05) == "D"
    assert gm.grade(-5.0, 0.0) == "E"
    assert gm.grade(9.0, None) == "C"        # okänd likviditet stänger A och B


def test_features_read_issue_size_against_market_cap():
    rows = [{"type": "rights_issue", "status": "announced", "event_date": "2026-11-25", "currency": "SEK",
             "gross_amount": 13.7e6, "guarantee_amount": 9e6, "guarantee_fee_pct": 12.0, "issue_price": 30.0,
             "subscription_commitments": 4.7e6, "shares_before": 1_373_703, "guarantee_utilized": None,
             "subscription_rate_pct": None, "guarantors": "Aqurat",
             "quote": "30 SEK per unit, motsvarande 15 SEK per aktie"}]
    points = [{"date": "2026-11-24", "close": 20.0, "volume": 3000.0}]
    from radar import liquidity
    f = gm.deal_features(liquidity._groups(rows)[0], rows, points)
    assert f["size_to_market_cap"] == pytest.approx(13.7e6 / (1_373_703 * 20.0), rel=1e-6)
    assert f["guarantee_share"] == pytest.approx(9 / 13.7, rel=1e-6)
    assert f["commitment_share"] == pytest.approx(4.7 / 13.7, rel=1e-6) and f["units"] is True
    assert f["terms"]["issue_price"] == 15.0
