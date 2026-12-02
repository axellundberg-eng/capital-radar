"""Faktortabeller och diagram till PDF:en, från modellens kalibreringsdata (guarantee-model --deals)."""
import json
import statistics
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager

src, outdir = Path(sys.argv[1]), Path(sys.argv[2])
deals = json.load(open(src, encoding="utf-8"))["deals"]

BLUE, INK, INK2, MUTED, GRID, SURFACE = "#2a78d6", "#0b0b0b", "#52514e", "#898781", "#e1e0d9", "#ffffff"
for f in ("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/arialbd.ttf"):
    font_manager.fontManager.addfont(f)
plt.rcParams.update({"font.family": "Arial", "font.size": 9, "axes.edgecolor": GRID, "text.color": INK,
                     "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": MUTED})


def bins(key, edges, labels, fmt=None):
    rows = []
    for (lo, hi), label in zip(edges, labels):
        sel = [d for d in deals if d.get(key) is not None and lo <= d[key] < hi]
        if not sel:
            continue
        unused = sum(d["unused"] for d in sel)
        rows.append({"label": label, "n": len(sel), "unused": unused, "rate": unused / len(sel),
                     "mean_used": statistics.fmean(d["utilized"] for d in sel)})
    return rows


def by(fn, labels):
    rows = []
    for label in labels:
        sel = [d for d in deals if fn(d) == label]
        if sel:
            unused = sum(d["unused"] for d in sel)
            rows.append({"label": label, "n": len(sel), "unused": unused, "rate": unused / len(sel),
                         "mean_used": statistics.fmean(d["utilized"] for d in sel)})
    return rows


tables = {
    "size": bins("size_to_market_cap", [(0, 0.3), (0.3, 0.6), (0.6, 99)], ["Under 30 %", "30–60 %", "Över 60 %"]),
    "fee": bins("fee_pct", [(0, 10.5), (10.5, 13), (13, 15.5), (15.5, 100)], ["≤ 10 %", "11–12 %", "13–15 %", "> 15 %"]),
    "guarantee": bins("guarantee_share", [(0, 0.4), (0.4, 0.7), (0.7, 0.9), (0.9, 9)], ["< 40 %", "40–70 %", "70–90 %", "≥ 90 %"]),
    "commitments": bins("commitment_share", [(0, 1e-9), (1e-9, 0.15), (0.15, 0.3), (0.3, 9)], ["Inga", "< 15 %", "15–30 %", "≥ 30 %"]),
    "units": by(lambda d: "Units" if d["units"] else "Bara aktier", ["Bara aktier", "Units"]),
    "trend": bins("trend_20d", [(-9, -0.2), (-0.2, 0), (0, 9)], ["Föll mer än 20 %", "Föll 0-20 %", "Steg"]),
    "period": by(lambda d: d["date"][:4] + (" H1" if d["date"][5:7] <= "06" else " H2"),
                 ["2025 H1", "2025 H2", "2026 H1", "2026 H2"]),
}
all_used = sorted(d["utilized"] for d in deals if d["utilized"] > 0)
tables["summary"] = {"n": len(deals), "unused": sum(d["unused"] for d in deals),
                     "used_n": len(all_used), "used_quartiles": statistics.quantiles(all_used, n=4),
                     "full": sum(u >= 0.95 for u in all_used), "small": sum(u < 0.2 for u in all_used)}
json.dump(tables, open(outdir / "tables.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def panel(ax, rows, title):
    x = range(len(rows))
    ax.bar(x, [100 * r["rate"] for r in rows], color=BLUE, width=0.62, zorder=2)
    for i, r in enumerate(rows):
        ax.text(i, 100 * r["rate"] + 2.5, f"{round(100 * r['rate'])} %", ha="center", va="bottom", fontsize=9,
                color=INK, fontweight="bold")
        ax.text(i, -9, f"{r['unused']} av {r['n']}", ha="center", va="top", fontsize=7.5, color=MUTED)
    ax.set_xticks(list(x), [r["label"] for r in rows], fontsize=8)
    ax.tick_params(axis="x", length=0, pad=2)
    ax.tick_params(axis="y", length=0)
    ax.set_ylim(0, 100)
    ax.set_yticks([0, 25, 50, 75, 100], ["0", "25", "50", "75", "100 %"], fontsize=7.5)
    ax.grid(axis="y", color=GRID, linewidth=0.6, zorder=0)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.set_title(title, loc="left", fontsize=9.5, color=INK, fontweight="bold", pad=8)


fig, axes = plt.subplots(1, 3, figsize=(7.4, 2.6), dpi=220)
panel(axes[0], tables["size"], "Emissionen mot börsvärdet")
panel(axes[1], tables["fee"], "Ersättning")
panel(axes[2], tables["period"], "Period")
fig.tight_layout(w_pad=2.2)
fig.subplots_adjust(bottom=0.2)
fig.savefig(outdir / "chart_factors.png", facecolor=SURFACE)

fig, axes = plt.subplots(1, 3, figsize=(7.4, 2.6), dpi=220)
panel(axes[0], tables["guarantee"], "Garantins andel av emissionen")
panel(axes[1], tables["commitments"], "Teckningsåtaganden")
panel(axes[2], tables["units"], "Typ av emission")
fig.tight_layout(w_pad=2.2)
fig.subplots_adjust(bottom=0.2)
fig.savefig(outdir / "chart_factors2.png", facecolor=SURFACE)
print(json.dumps({k: v for k, v in tables.items()}, ensure_ascii=False)[:3000])
