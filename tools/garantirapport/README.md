# Garantirapporten och omläsningen av garantinyheter (december 2026)

Skript som användes för rapporten `docs/Garantier_lardomar_och_lonsamhetsmodell.pdf` och för omläsningen
av garantinyheter som kapades vid 12 000 tecken. De körs inte av appen.

## Rapporten
1. På servern: `python -m radar guarantee-model --loo --deals > gmodel.json` (kalibreringsdata och träffsäkerhet).
   Pågående affärer och exempel hämtades med små skript mot `radar.guarantee.build(...)`
   (`open.json`, `examples.json`: `profit_model.prediction` per bolag och belopp).
2. Lokalt (kräver `matplotlib` och `reportlab`, typsnitt från `C:/Windows/Fonts/arial*.ttf`):
   - `python charts.py <mapp>/gmodel.json <mapp>` skriver `tables.json` och diagrammen.
   - `python build_pdf.py <mapp> <utfil.pdf>` bygger PDF:en av `tables.json`, `gmodel.json`, `open.json`,
     `examples.json`. Rådgivartabellen och några siffror i texten är inskrivna för hand.

## Omläsningen av kapade garantinyheter
- `rerun_guar.py [ARBETARE ANTAL]`: hämtar texten igen och kör samma extraktion som radarn för nyheter med
  garantibelopp men utan ersättning; sparar före/efter per dokument i `/data/rerun_guar.jsonl`. Kan köras om
  och delas på flera arbetare.
- `compare_rerun.py`: vad som blev bättre och vad som kan ha blivit sämre.
- `merge2.py ID ...`: lagar typer och fält som försvann, utan att ta bort förbättringar (se docstring).
- `merge_docs.py ID ...`: fyller i fält som försvann och lägger tillbaka händelsetyper som saknas.
- `restore_docs.py ID ...`: återställer ett dokuments händelser helt från säkerhetskopian.

Säkerhetskopian före omläsningen hette `/data/radar-pre-rerun-20261202.db` på servern.
