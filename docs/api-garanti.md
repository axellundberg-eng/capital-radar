# API-kontrakt: fliken Garanti

Delas av backend (web.py) och gränssnittet (static/app.js). Alla belopp i SEK om inget annat anges.
Fält som saknas skickas som null; gränssnittet visar då "—" eller döljer raden.

## GET /api/search?q=<text>&limit=20
Sök bolag på namn, ticker eller ISIN (skiftlägesokänsligt, delsträng). Tom q ger [].
[{"id": 313, "name": "Scibase Holding", "symbol": "SCIB", "isin": "SE...", "market": "...",
  "band": "3_9", "runway_today": 6.4}]

## GET /api/guarantee/{company_id}
{
  "company": {"id", "name", "symbol", "isin", "market", "segment", "sector"},
  "runway": {"band", "runway_today", "runway_cash_today", "runway_pro_forma", "cash_today", "monthly_burn",
             "currency", "period_end", "months_since_report", "burn_basis", "flags", "flag_text"},
  "need": {...need_breakdown från qualify, SEK...} eller null,
  "market": {"market_cap", "price", "price_change_1m_pct", "price_change_3m_pct", "price_change_12m_pct",
             "avg_daily_turnover_3m", "avg_daily_volume_3m", "high_52w", "low_52w", "as_of", "source", "error"},
  "capacity": {"need_share_of_market_cap_pct", "turnover_days_for_need", "assessment": "lätt|möjlig|svår|okänd",
               "reasons": ["..."]},
  "insiders": [{"date", "person", "role", "transaction", "volume", "price", "value", "currency"}],   nyast först, max 50
  "insider_summary": {"months": 6, "buys": SEK, "sells": SEK, "net": SEK, "buyers": n, "sellers": n},
  "emissions_24m": n,
  "financing": [...recent_financing-poster med villkor, dilution_pct, paid_in_shares...],
  "authorization": {...} eller null,
  "next_report": {"date", "title"} eller null,
  "updated_at": "ISO-tid"
}
404 om bolaget saknas.

## Tillägg (v2): ägare, blankning, garantihistorik, teckningsoptioner
Nya fält i GET /api/guarantee/{company_id} (null eller [] när underlag saknas):

  "owners": {"as_of": "YYYY-MM-DD", "source_document_id": n, "source_title": "...",
             "top": [{"name", "shares", "pct_capital", "pct_votes"}],      största först, max 15
             "top3_pct": tal, "top10_pct": tal, "free_float_estimate_pct": tal},
  "short_positions": [{"holder", "pct", "date"}],                         aktuella, störst först
  "short_total_pct": tal,
  "guarantee_history": {
      "issues": [{"date", "type", "amount", "subscription_rate_pct", "guarantee_amount",
                  "guarantee_utilized", "guarantee_fee_pct", "guarantors"}],   nyast först
      "guarantors": [{"name", "issues", "avg_fee_pct"}],                   oftast förekommande först
      "avg_subscription_rate_pct": tal},
  "warrants_outstanding": [{"date", "exercise_price", "exercise_start", "exercise_end", "amount", "currency"}]

Bedömningen i "capacity" får nya skäl när underlaget finns: hög ägarkoncentration (top3 > 50 %) gör
garantin lättare (större ägare kan teckna), hög blankning (> 2 %) och låg historisk teckningsgrad
(< 60 %) gör den svårare.

## liquidity (utförsäljning vid 20 % av dagsvolymen)

Garanten säljer alltid direkt, men aldrig mer än 20 % av dagens volym. Se `src/radar/liquidity.py`.

- `capacity`: `turnover_per_day` (median 60 handelsdagar, annars snitt 3 mån; `turnover_basis`),
  `sell_per_day`, `days_full_utilization` (dagar att sälja ut `amount` = 1 MSEK om garantin tas i anspråk helt),
  `max_guarantee_10d`, `max_guarantee_20d`.
- `deals`: tidigare garantier i bolaget, nyast först. Villkor (`guarantee_amount`, `fee_pct`, `fee_in_shares`,
  `issue_price`, `subscription_rate_pct`, `utilized_share`, `utilized_estimated`) och utfall per `amount`:
  `result` (kr), `result_pct`, `exit` (dagar, intäkt, `complete`, `open`) eller `missing` (skäl).
  Försäljningen startar `registration_days` (10) handelsdagar efter utfallet; ej sålt efter
  `max_exit_days` (60) räknas som fastnat och värderas till sista kurs.
  Teckningskursen räknas per aktie: står "motsvarande X SEK per aktie" bredvid priset per unit används
  det. Ligger teckningskursen över 1,3 x kursen före beskedet (pris per unit utan priset per aktie) blir
  `missing` "teckningskursen per aktie saknas (pris per unit)" i stället för en falsk förlust.

## profit_model (lönsamhetsmodell, `?amount=` i kronor, standard 1 000 000)

Bolagets senaste garantiaffär, pågående (`deal.status` "open") eller avgjord ("decided"). Se
`src/radar/guarantee_model.py`; kalibrering och träffsäkerhet: `python -m radar guarantee-model --loo`.
null om bolaget saknar registrerad garanti. `amount` styr också `liquidity`.

- `deal`: `date`, `status`, `gross_amount`, `guarantee_amount`, `fee_pct`, `fee_in_shares`, `issue_price`
  (per aktie), `guarantors`, `subscription_rate_pct`, `utilized_share`.
- `features`: faktorerna i sannolikheten: `guarantee_share` (garanti / emission), `size_to_market_cap`
  (emission / börsvärde före beskedet), `fee_pct`. null = okänd, räknas som typisk.
- `signals`: visas men ingår inte i sannolikheten: `commitment_share`, `units`, `trend_20d`,
  `market_cap_before`, `latest_close`, `latest_date`, `price_vs_issue_pct`.
- `prediction`: `p_unused` (chans att garantin inte används), `expected_return_pct`, `expected_result` (kr),
  `p_stuck` (risk att inte hinna sälja på 60 dagar vid 20 % av volymen), `p_loss`, `result_if_unused_pct`,
  `median_if_used_pct`, `worst_decile_pct`, `days_if_fully_used`, `max_amount` (största belopp med
  risk att fastna högst `model.stuck_limit`), `grade` A–E, `drivers` (faktor, värde, typiskt värde,
  `effect` i log-odds: positivt = större chans att slippa köpa), `missing` (t.ex. "ersättningen saknas").
- `model`: `n`, `n_recent`, `unused_rate_all`, `unused_rate_recent`, `exit_ratio` (kurs vid utförsäljning /
  teckningskurs när garantin använts), `n_exit`, `illiquid_haircut`, `price_factor`, `stuck_limit`,
  `max_exit_days`, `sell_share_pct`, `fitted_on`.

Betyg: A >= 8 % förväntat och risk att fastna <= 5 %; B >= 5 % och <= 10 %; C >= 2 % och <= 20 %;
D >= -2 % och <= 40 %; annars E. Okänd omsättning räknas som 20 % risk att fastna.
