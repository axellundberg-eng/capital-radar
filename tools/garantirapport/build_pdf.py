"""Bygger PDF:en "Emissionsgarantier: lärdomar och lönsamhetsmodell" ur radarns kalibreringsdata."""
import json
import sys
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table,
                                TableStyle, ListFlowable, ListItem)

work, out = Path(sys.argv[1]), Path(sys.argv[2])
tables = json.load(open(work / "tables.json", encoding="utf-8"))
examples = json.load(open(work / "examples.json", encoding="utf-8"))
open_deals = json.load(open(work / "open.json", encoding="utf-8"))
gm = json.load(open(work / "gmodel.json", encoding="utf-8"))
model, loo = gm["model"], gm["leave_one_out"]

pdfmetrics.registerFont(TTFont("Arial", "C:/Windows/Fonts/arial.ttf"))
pdfmetrics.registerFont(TTFont("Arial-Bold", "C:/Windows/Fonts/arialbd.ttf"))
pdfmetrics.registerFont(TTFont("Arial-Italic", "C:/Windows/Fonts/ariali.ttf"))
pdfmetrics.registerFontFamily("Arial", normal="Arial", bold="Arial-Bold", italic="Arial-Italic", boldItalic="Arial-Bold")

INK, INK2, MUTED, LINE, ACCENT, SOFT = (colors.HexColor(c) for c in
                                        ("#0b0b0b", "#52514e", "#898781", "#e1e0d9", "#1c5cab", "#f0f5fc"))
GOOD, BAD = colors.HexColor("#1b7a4b"), colors.HexColor("#b3261e")

base = ParagraphStyle("base", fontName="Arial", fontSize=9.6, leading=13.6, textColor=INK, alignment=TA_LEFT)
S = {
    "title": ParagraphStyle("title", parent=base, fontName="Arial-Bold", fontSize=22, leading=27, spaceAfter=4),
    "subtitle": ParagraphStyle("subtitle", parent=base, fontSize=11, leading=15, textColor=INK2, spaceAfter=14),
    "h1": ParagraphStyle("h1", parent=base, fontName="Arial-Bold", fontSize=14, leading=18, spaceBefore=14,
                         spaceAfter=6, textColor=ACCENT),
    "h2": ParagraphStyle("h2", parent=base, fontName="Arial-Bold", fontSize=11, leading=15, spaceBefore=10,
                         spaceAfter=4),
    "body": ParagraphStyle("body", parent=base, spaceAfter=6),
    "small": ParagraphStyle("small", parent=base, fontSize=8, leading=11, textColor=MUTED, spaceAfter=6),
    "cell": ParagraphStyle("cell", parent=base, fontSize=8.4, leading=11),
    "cellb": ParagraphStyle("cellb", parent=base, fontSize=8.4, leading=11, fontName="Arial-Bold"),
    "box": ParagraphStyle("box", parent=base, fontSize=9.6, leading=13.6),
}


def P(text, style="body"):
    return Paragraph(text, S[style])


def bullets(items, style="body"):
    return ListFlowable([ListItem(P(t, style), leftIndent=12, bulletColor=ACCENT) for t in items],
                        bulletType="bullet", start="•", leftIndent=12, bulletFontSize=9)


def table(rows, widths, header=True, align_right_from=1):
    data = [[P(c, "cellb" if (header and i == 0) else "cell") if isinstance(c, str) else c for c in row]
            for i, row in enumerate(rows)]
    t = Table(data, colWidths=[w * mm for w in widths], repeatRows=1 if header else 0)
    style = [("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.4, LINE),
             ("TOPPADDING", (0, 0), (-1, -1), 3.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
             ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4)]
    if header:
        style += [("BACKGROUND", (0, 0), (-1, 0), SOFT), ("LINEBELOW", (0, 0), (-1, 0), 0.8, ACCENT)]
    t.setStyle(TableStyle(style))
    return t


def box(flowables):
    t = Table([[flowables]], colWidths=[170 * mm])
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), SOFT), ("LEFTPADDING", (0, 0), (-1, -1), 10),
                           ("RIGHTPADDING", (0, 0), (-1, -1), 10), ("TOPPADDING", (0, 0), (-1, -1), 8),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 8), ("LINEBEFORE", (0, 0), (0, -1), 2.5, ACCENT)]))
    return t


def pct(x, d=0):
    return "—" if x is None else f"{x:.{d}f} %".replace(".", ",").replace("-", "−")


def signed(x, d=1):
    return "—" if x is None else (("+" if x > 0 else "") + f"{x:.{d}f} %").replace(".", ",").replace("-", "−")


def kr(x):
    if x is None:
        return "—"
    return f"{x / 1e6:.1f} MSEK".replace(".", ",") if abs(x) >= 1e6 else f"{round(x / 1000):,} tkr".replace(",", " ")


summary = tables["summary"]
q = summary["used_quartiles"]
recent_rate = model["unused_rate_recent"]
story = []

# --- Försättsblad och sammanfattning ---------------------------------------------------------------
story += [P("Emissionsgarantier", "title"),
          P("Lärdomar, lönsamhetsmodell och regler för att garantera utan att spekulera<br/>"
            "Underlag: Capital Radar, 98 garantier november 2024 till november 2026. Version 2 december 2026.",
            "subtitle")]
story.append(box([P("<b>Slutsatsen på en rad:</b> en garanti är en försäkringsaffär. Intäkten är ersättningen, "
                    "och det enda som kan göra den till en förlustaffär är att du tvingas köpa aktier du inte "
                    "kan sälja. Bestäm därför beloppet efter aktiens likviditet, inte efter bolagets historia.", "box")]))
story.append(Spacer(1, 8))
story.append(P("De viktigaste lärdomarna", "h1"))
story.append(bullets([
    f"<b>Räkna med att köpa aktier.</b> Garanterna slapp köpa i {summary['unused']} av {summary['n']} garantier "
    f"(37 %), men bara i {round(100 * recent_rate)} % de senaste tolv månaderna och 18 % andra halvåret 2026.",
    "<b>Emissionens storlek mot börsvärdet är den starkaste signalen.</b> Under 30 % av börsvärdet slapp "
    "garanterna köpa i 9 av 16 fall. Över 30 % i 0 av 20.",
    "<b>Hög ersättning betyder hög risk.</b> Med 10 % eller lägre slapp garanterna köpa i 55 % av fallen, "
    "med 13 % eller mer i 26 %. Ersättningen är marknadens prissättning av risken, inte en bonus.",
    f"<b>När garantin används blir det ofta mycket.</b> I median tas {round(100 * q[1])} % av garantin i anspråk, "
    f"och i {summary['full']} av {summary['used_n']} fall nästan hela (95 % eller mer).",
    "<b>Likviditeten avgör om du förlorar pengar.</b> Kursen vid utförsäljningen har i median varit 86 % av "
    "teckningskursen. Det tål en ersättning på 12 % om du kan sälja dig ur positionen inom några veckor, "
    "men inte om du fastnar i månader.",
    "<b>Unitemissioner och symboliska åtaganden är varningstecken.</b> Unitemissioner: 29 % utan att garantin "
    "användes, mot 40 % för vanliga aktieemissioner. Teckningsåtaganden under 15 %: bara 20 %.",
    "<b>Kräv kontant ersättning och sprid riskerna.</b> Ersättning i aktier är fler aktier att sälja. Många små "
    "garantier ger en jämnare avkastning än några få stora.",
]))

# --- Hur pengarna går ------------------------------------------------------------------------------
story.append(P("1. Hur en garanti tjänar och förlorar pengar", "h1"))
story.append(P("Garanten lovar att teckna de aktier som marknaden inte tecknar, mot en ersättning (oftast 10–20 % "
               "av det garanterade beloppet). Ordningen vid tilldelning är nästan alltid densamma: först de som "
               "tecknar med teckningsrätter, sedan de som tecknar utan (där ingår åtaganden utan företrädesrätt), "
               "sist garanterna. Garantin fyller alltså exakt det som marknaden inte tecknar."))
story.append(P("Som undergarant via en bank eller ett emissionsinstitut (till exempel Pareto eller Aqurat) är "
               "ekonomin densamma: du får din andel av ersättningen och köper din andel av det som fattas. "
               "Din andel är ditt belopp delat med hela garantin. 1,5 MSEK av 9 MSEK (Fluicell) är en sjättedel, "
               "1,5 MSEK av 50,6 MSEK (BlincVision) är 3 %."))
story.append(table([
    ["Utfall", "Vad som händer", "Resultat"],
    ["Fulltecknad", "Garantin används inte. Kontant ersättning betalas ut.", "Ersättningen, till exempel +12 %"],
    ["Delvis", "Du köper din andel av det som fattas, till teckningskursen, och säljer direkt.",
     "Ersättningen minus förlusten vid utförsäljning"],
    ["Hela garantin", "Du köper hela ditt belopp. Aktien ligger oftast under teckningskursen.",
     "Kan bli förlust, särskilt om aktien är illikvid"],
], [32, 88, 50]))
story.append(Spacer(1, 4))
story.append(P("Aktierna kan säljas först när emissionen är registrerad, oftast cirka tio handelsdagar efter utfallet. "
               "Därefter säljs högst 20 % av dagens volym. Det som inte är sålt efter 60 handelsdagar räknas som att "
               "du har fastnat."))

# --- Vad datan säger -------------------------------------------------------------------------------
story.append(PageBreak())
story.append(P("2. Vad 98 garantier säger", "h1"))
story.append(P("Diagrammen visar andelen garantier där garanterna slapp köpa aktier, uppdelat på faktorer. "
               "Siffran under varje stapel är antal affärer. Små grupper är osäkra; läs riktningen, inte decimalerna."))
story.append(Image(str(work / "chart_factors.png"), width=170 * mm, height=170 * mm * 2.6 / 7.4))
story.append(Spacer(1, 4))
story.append(Image(str(work / "chart_factors2.png"), width=170 * mm, height=170 * mm * 2.6 / 7.4))
story.append(P("Storlek mot börsvärdet kräver dagsdata före beskedet och finns därför för 36 affärer. "
               "Ersättning saknas i 15 affärer.", "small"))
story.append(P("Så tolkar du det", "h2"))
story.append(bullets([
    "<b>Storlek mot börsvärdet:</b> en emission på mer än en tredjedel av börsvärdet kräver att många nya pengar "
    "kommer in. I radarns data har garantin då alltid använts.",
    "<b>Ersättning:</b> de som arrangerar emissionen vet hur svår den är och sätter ersättningen därefter. "
    "Hög ersättning är en signal att vara försiktig, inte ett skäl att gå in med mer.",
    "<b>Garantins andel:</b> en garanti som täcker nästan hela emissionen används till en mindre andel "
    "(i snitt 30 % mot 50 % för små garantier), eftersom det som fattas fördelas på en större garanti.",
    "<b>Åtaganden:</b> symboliska åtaganden (under 15 %) var sämst. Åtaganden på 30 % eller mer gav lägst "
    "användning (i snitt 29 % av garantin).",
    "<b>Marknadsläget:</b> 2025 andra halvåret slapp garanterna köpa i 61 %, 2026 andra halvåret i 18 %. "
    "Modellen följer därför de senaste tolv månaderna.",
    "<b>Kursen före beskedet:</b> aktier som stigit de 20 dagarna före beskedet slapp i 5 av 11 fall, "
    "aktier som fallit i 5 av 30.",
]))

story.append(P("Utförsäljningar med rena kursdata", "h2"))
story.append(P("Nitton garantier där garantin användes har dagsdata för hela utförsäljningen. Kvoten är vad aktierna "
               "gav i snitt delat med teckningskursen (1,00 = sålt till teckningskursen)."))
exits = [d for d in gm["deals"] if d.get("exit_ratio") is not None]
exit_rows = [["Bolag", "Utfall", "Andel av garantin som användes", "Kvot vid utförsäljning"]]
for d in sorted(exits, key=lambda d: d["exit_ratio"]):
    exit_rows.append([d["company"], d["date"], pct(100 * d["utilized"]), f"{d['exit_ratio']:.2f}".replace(".", ",")])
story.append(table(exit_rows, [60, 28, 46, 36]))
story.append(P("Median 0,86. Spridningen är stor (0,31–1,46), och modellen räknar med hela spridningen, inte bara "
               "snittet. I unitemissionerna (U) räknas bara aktierna, inte optionerna som följer med, så kvoten är där "
               "försiktig (Wästbygg och Alligator).", "small"))

# --- Rådgivare -------------------------------------------------------------------------------------
story.append(P("3. Rådgivarna", "h1"))
story.append(P("Rådgivaren läses ur pressmeddelandena; en affär med flera rådgivare räknas för alla. Resultat per "
               "1 MSEK finns bara där dagsdata täcker utförsäljningen."))
story.append(table([
    ["Rådgivare", "Affärer", "Garantin användes inte", "Snitt använd", "Snittersättning", "Resultat per 1 MSEK"],
    ["Mangold", "19", "42 %", "27 %", "14,1 %", "+15, +13, +10, 0, −12, −48"],
    ["Eminova", "6", "50 %", "28 %", "15,5 %", "+18, +15, +14"],
    ["Corpura", "7", "29 %", "20 %", "15,8 %", "—"],
    ["DNB Carnegie", "9", "22 %", "38 %", "12,1 %", "+10, +7, +7"],
    ["Redeye", "9", "33 %", "54 %", "13,6 %", "+22, +19, +10, −12"],
    ["Navia CF", "5", "0 %", "47 %", "13,4 %", "+13, 0"],
    ["Bergs Securities", "6", "0 %", "63 %", "13,7 %", "−3, −21"],
    ["Vator Securities", "16", "12 %", "58 %", "14,1 %", "+22, +19, +13, 0, 0, −21, −33, −48"],
], [36, 16, 30, 22, 26, 40]))
story.append(P("Mönstret: Mangold, Eminova och Corpura har haft lägst användning bland rådgivarna med volym; Vator och "
               "Bergs högst. Det speglar delvis vilka bolag de tar sig an. Använd rådgivaren som en sista "
               "kontroll, aldrig som huvudskäl: likviditet och storlek mot börsvärdet väger tyngre.", "small"))

# --- Modellen --------------------------------------------------------------------------------------
story.append(PageBreak())
story.append(P("4. Lönsamhetsmodellen", "h1"))
story.append(P("Modellen finns i Capital Radar (fliken Garanti, kortet Lönsamhetsmodell, med eget garantibelopp) och "
               "räknar ut vad en garanti förväntas ge när allt säljs direkt. Den har tre delar, alla kalibrerade på "
               "radarns egna utfall och omräknade varje dag:"))
story.append(table([
    ["Del", "Vad den gör", "Underlag"],
    ["1. Chans att slippa köpa",
     "Logistisk regression på emissionen mot börsvärdet, ersättningen och garantins andel. Nivån följer de "
     "senaste tolv månaderna.", f"{model['n']} garantier, varav {model['n_recent']} senaste tolv månaderna"],
    ["2. Hur mycket som används", "Historisk fördelning när garantin används.",
     f"{summary['used_n']} affärer: kvartiler {pct(100 * q[0])}, {pct(100 * q[1])}, {pct(100 * q[2])}"],
    ["3. Vad aktierna ger",
     "Historiska kvoter mellan kursen vid utförsäljningen och teckningskursen. Sälj högst 20 % av volymen; det som "
     "inte hinner säljas på 60 dagar får 30 % rabatt.", f"{model['n_exit']} utförsäljningar plus ett försiktigt utgångsvärde (0,85)"],
], [36, 84, 50]))
story.append(Spacer(1, 6))
story.append(P("Vad faktorerna väger", "h2"))
w = model["weights"]
st = model["stats"]
story.append(table([
    ["Faktor", "Typiskt värde", "En standardavvikelse", "Effekt på chansen att slippa köpa"],
    ["Emissionen mot börsvärdet", pct(100 * st["size_to_market_cap"][0]), pct(100 * st["size_to_market_cap"][1]),
     f"Starkast: {w[2]:+.2f}".replace(".", ",").replace("-", "−") + " i log-odds per standardavvikelse"],
    ["Ersättning", pct(st["fee_pct"][0], 1), pct(st["fee_pct"][1], 1),
     f"{w[3]:+.2f} (högre ersättning, mindre chans)".replace(".", ",").replace("-", "−")],
    ["Garantins andel av emissionen", pct(100 * st["guarantee_share"][0]), pct(100 * st["guarantee_share"][1]),
     f"{w[1]:+.2f} (större andel, större chans)".replace(".", ",").replace("-", "−")],
], [46, 26, 32, 66]))
story.append(Spacer(1, 6))
story.append(P("Hur träffsäker är den?", "h2"))
story.append(P(f"Testad utan efterhandskunskap (varje affär förutsagd med en modell som inte sett den): Brier-poäng "
               f"{loo['brier_model']:.3f} mot {loo['brier_base']:.3f} för att alltid gissa snittet, alltså "
               f"{loo['improvement_pct']:.1f} %".replace(".", ",") + " bättre. " +
               "Det är en verklig men liten förbättring. Modellens styrka är inte att spå enskilda emissioner utan "
               "att väga ihop sannolikhet, likviditet och förlust vid utförsäljning till ett belopp du klarar."))
story.append(P("Betygsskala", "h2"))
story.append(table([
    ["Betyg", "Förväntad avkastning", "Risk att fastna", "Innebörd"],
    ["A", "minst 8 %", "högst 5 %", "Bra affär, beloppet ryms gott"],
    ["B", "minst 5 %", "högst 10 %", "Bra, normalt belopp"],
    ["C", "minst 2 %", "högst 20 %", "Godtagbar, överväg mindre belopp"],
    ["D", "minst −2 %", "högst 40 %", "Svag: för stort belopp eller för hög risk"],
    ["E", "lägre", "högre", "Avstå"],
], [16, 40, 34, 80]))
story.append(P("Okänd omsättning räknas som 20 % risk att fastna (stänger A och B). Modellen visar också det största "
               "belopp där risken att fastna är högst 10 %.", "small"))

# --- Exempel ----------------------------------------------------------------------------------------
story.append(PageBreak())
story.append(P("5. Exempel: dina två garantier", "h1"))
b, f15, f03 = examples["380_1500000"], examples["189_1500000"], examples["189_300000"]
rows = [["", "BlincVision 1,5 MSEK", "Fluicell 1,5 MSEK", "Fluicell 0,3 MSEK"]]
for label, key, fmt in [("Chans att slippa köpa", "p_unused", lambda v: pct(100 * v)),
                        ("Förväntad avkastning", "expected_return_pct", signed),
                        ("Förväntat resultat", "expected_result", kr),
                        ("Risk att fastna", "p_stuck", lambda v: pct(100 * v)),
                        ("Risk för förlust", "p_loss", lambda v: pct(100 * v)),
                        ("Sämsta tiondelen", "worst_decile_pct", signed),
                        ("Sälja ut vid full tilldelning", "days_if_fully_used", lambda v: f"{v:.0f} dagar"),
                        ("Största belopp (risk att fastna ≤ 10 %)", "max_amount", kr),
                        ("Betyg", "grade", lambda v: v)]:
    rows.append([label] + [fmt(x[key]) for x in (b, f15, f03)])
story.append(table(rows, [56, 38, 38, 38]))
story.append(Spacer(1, 4))
story.append(P("BlincVision är riskablare som bolag (svag kursmarginal, få åtaganden) men likvid: hela garantin kan "
               "säljas ut på cirka nio dagar. Fluicell har bättre åtaganden men omsätter cirka 86 tkr om dagen; "
               f"med 1,5 MSEK finns {round(100 * f15['p_stuck'])} % risk att fastna. Samma garanti på 0,3 MSEK har ingen "
               "risk att fastna. Beloppet, inte bolaget, avgör risken. Med 19 utförsäljningar i underlaget (mot 10 i "
               "första versionen) har förlusten när garantin används blivit större, så alla betyg har sjunkit något."))

story.append(P("Pågående garantier i radarn (per 1 MSEK)", "h2"))
od = [["Bolag", "Besked", "Ersättning", "Chans att slippa", "Förväntat", "Risk att fastna", "Maxbelopp", "Betyg"]]
for d in open_deals:
    od.append([d["name"], d["date"], pct(d["fee"]) if d["fee"] is not None else "saknas", pct(100 * d["p_unused"]),
               signed(d["ret"]), "okänd" if d["stuck"] is None else pct(100 * d["stuck"]), kr(d["max"]),
               d["grade"] or "—"])
story.append(table(od, [40, 20, 18, 20, 18, 20, 20, 14]))
story.append(P("\"Okänd\" betyder att dagsdata saknas (främst Spotlight och NGM), så utförsäljningen inte kan räknas.",
               "small"))

# --- Checklista ------------------------------------------------------------------------------------
story.append(PageBreak())
story.append(P("6. Checklista före du skriver på", "h1"))
story.append(table([
    ["Fråga", "Gräns och varför"],
    ["Hur stor är emissionen mot börsvärdet?", "Över 30 %: räkna med att garantin används."],
    ["Hur hög är ersättningen?", "13 % eller mer: marknaden ser hög risk. Ta inte större belopp för att ersättningen är hög."],
    ["Hur mycket måste marknaden teckna innan garantin slipper användas?",
     "Räkna bort åtagandena som ligger före garantin. Ju mer marknaden måste teckna, desto större risk."],
    ["Hur stor andel av garantin är din?", "Din andel av det som fattas är ditt belopp delat med hela garantin."],
    ["Hur många dagar tar det att sälja ut hela beloppet vid 20 % av volymen?",
     "Mer än 20 dagar: minska beloppet. Använd modellens maxbelopp. Andra garanter säljer samtidigt."],
    ["Kontant ersättning?", "Kräv det. Ersättning i aktier är fler aktier att sälja i samma illikvida aktie."],
    ["Units: får du units eller bara aktier?", "Avtalet ska säga units, annars följer optionerna inte med."],
    ["Kursmarginal och trend?", "Marginal under cirka 10 % mot teckningskursen och fallande kurs före beskedet är varningar."],
    ["Behöver bolaget pengarna akut?", "Låg kassa ökar sannolikheten att emissionen genomförs oavsett pris, inte att den tecknas."],
    ["Rådgivarens historik?", "Sista kontroll, aldrig huvudskäl."],
    ["Hur stor del av ditt kapital ligger i garantin?", "Sätt ett tak per affär och sprid på många garantier."],
], [70, 100]))

story.append(P("7. Så undviker du att spekulera", "h1"))
story.append(bullets([
    "<b>Ersättningen är intäkten; aktierna är ett lager som ska tömmas.</b> Bedöm varje affär som ersättning minus "
    "förlust vid utförsäljning, aldrig som en kursuppgång du hoppas på.",
    "<b>Sälj från första handelsdagen, högst 20 % av dagsvolymen</b>, även när kursen känns låg. Att vänta på en "
    "bättre kurs är att spekulera.",
    "<b>Köp aldrig mer</b>, varken aktier, teckningsrätter eller BTA, för att snitta ner.",
    "<b>Garantera aldrig för att få exponering</b> mot ett bolag du tror på. Vill du äga aktien är det en annan affär.",
    "<b>Ingen kapitalförsäkring och ingen hållning.</b> Ersättningsaktier säljs direkt i aktiebolaget; då beskattas "
    "realiserat värde (20,6 %) och du riskerar inte att skatta på ett värde som sedan försvinner.",
    "<b>Bestäm beloppet innan du läser bolagets historia:</b> likviditeten ger maxbeloppet, ersättningen och "
    "storleken ger sannolikheten. Bolagets framtidsplaner ändrar inte hur många aktier som går att sälja per dag.",
    "<b>Mät portföljen, inte enskilda affärer.</b> Med en chans på cirka 25–30 % att slippa köpa kommer flera "
    "affärer att ge små förluster. Det är priset för de som ger full ersättning.",
]))

story.append(P("8. Begränsningar", "h1"))
story.append(bullets([
    "Underlaget börjar i november 2024 och gäller bara bolag i Capital Radar (98 garantier med känt utfall).",
    "Hur mycket av garantin som användes är ofta uppskattat från teckningsgraden; bolagen räknar teckningsgrad olika.",
    "Dagsdata finns från november 2025. Därför finns storlek mot börsvärdet för 36 affärer och rena utförsäljningar "
    "för 19. Kvoten vid utförsäljning kombineras med ett försiktigt utgångsvärde.",
    "150 garantinyheter som kapades vid inläsningen lästes om 2 december; ersättningen saknas nu i 15 av 98 affärer. "
    "Där omläsningen tappade uppgifter lades de tillbaka från säkerhetskopian.",
    "Modellen antar att andelen som används och kursen vid utförsäljningen är oberoende. I verkligheten sammanfaller "
    "hög användning ofta med låg kurs, så den sämsta tiondelen kan vara sämre än modellen visar.",
    "Andra garanter säljer samtidigt som du, så det verkliga utrymmet i volymen kan vara mindre än 20 %.",
    "Wyld Networks (+358 %) är uteslutet som datafel. Unitpriser utan pris per aktie räknas inte som utfall.",
], "small"))


def decorate(canvas, doc):
    canvas.saveState()
    canvas.setFont("Arial", 7.5)
    canvas.setFillColor(MUTED)
    canvas.drawString(20 * mm, 12 * mm, "Capital Radar · Emissionsgarantier: lärdomar och lönsamhetsmodell")
    canvas.drawRightString(190 * mm, 12 * mm, f"Sida {doc.page}")
    canvas.restoreState()


doc = SimpleDocTemplate(str(out), pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm, topMargin=18 * mm,
                        bottomMargin=20 * mm, title="Emissionsgarantier: lärdomar och lönsamhetsmodell",
                        author="Capital Radar", subject="Garantier, lönsamhetsmodell och checklista")
doc.build(story, onFirstPage=decorate, onLaterPages=decorate)
print("ok", out)
