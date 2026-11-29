"""RSK-05 · Figure F6 : risque de s2->s4 et retour sur A (traces SYNTHÉTIQUES).

Régénère results/rsk-05/figure-F6-risque-retour.png depuis les fichiers produits
par rsk05_traces.py. Nécessite matplotlib (hors requirements-dev).

    python tests/integration/rsk05_figure.py .
"""
import csv, json, sys
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
repo = sys.argv[1]
rows = list(csv.DictReader(open(f"{repo}/results/rsk-05/traces-F6-F12-I.csv", encoding="utf-8")))
summary = json.load(open(f"{repo}/results/rsk-05/resume-traces.json", encoding="utf-8"))["traces"]
series = [("RD15", "#2a78d6"), ("RD30", "#eb6834"), ("RD60", "#1baf7a"), ("R", "#eda100")]
INK, MUTED, GRID = "#0b0b0b", "#52514e", "#e4e3df"
fig, ax = plt.subplots(figsize=(9.5, 4.6), dpi=150)
fig.patch.set_facecolor("#fcfcfb"); ax.set_facecolor("#fcfcfb")
ax.axvspan(60, 120, color="#f0efec", zorder=0)
ax.text(90, 1.02, "perturbation F6", ha="center", va="bottom", color=MUTED, fontsize=8)
for y, label, dy, va in ((0.15, "0,15 : indicateur mesuré", 0.006, "bottom"), (0.1331, "0,1331 : seuil de retour", -0.006, "top")):
    ax.axhline(y, color=MUTED, lw=1, ls=(0, (4, 3)), zorder=1)
    ax.text(2, y + dy, label, va=va, ha="left", color=MUTED, fontsize=7.5)
for name, color in series:
    pts = [(float(r["t"]), float(r["R_s2_s4"])) for r in rows if r["profile"] == "F6" and r["strategy"] == name and r["R_s2_s4"]]
    if not pts:
        continue
    t, R = zip(*pts)
    ax.plot(t, R, color=color, lw=2, label=name, zorder=3, solid_capstyle="round")
    s = summary[f"F6-{name}"]
    if s["return_to_A_t"]:
        x = s["return_to_A_t"]; y = s["R_at_return"]
        ax.plot([x], [y], "o", ms=8, color=color, mec="#fcfcfb", mew=2, zorder=4)
lines = ["Retour sur A (point) / premier R < 0,15 :"]
for name, _ in series:
    s_ = summary[f"F6-{name}"]
    back = f"{s_['return_to_A_t']:.0f} s" if s_["return_to_A_t"] else "pas de retour"
    rec = f"{s_['score_below_0_15_t']:.0f} s" if s_["score_below_0_15_t"] else "non atteint"
    lines.append(f"{name:<5} retour {back:<14} R < 0,15 : {rec}")
ax.text(205, 0.83, chr(10).join(lines), va="top", ha="left", fontsize=7.8, color=INK, family="monospace", linespacing=1.5)
ax.set_xlim(0, 300); ax.set_ylim(0, 1.08)
ax.set_xlabel("temps de l'essai (s)", color=MUTED, fontsize=9)
ax.set_ylabel("risque R(s2→s4)", color=MUTED, fontsize=9)
ax.grid(axis="y", color=GRID, lw=0.8); ax.set_axisbelow(True)
for side in ("top", "right"): ax.spines[side].set_visible(False)
for side in ("left", "bottom"): ax.spines[side].set_color(GRID)
ax.tick_params(colors=MUTED, labelsize=8)
ax.legend(loc="upper left", bbox_to_anchor=(0.005, 0.86), frameon=False, fontsize=8, ncol=1, labelcolor=INK, title="stratégie", title_fontsize=8)
ax.set_title("RSK-05 · F6 : le retour sur A suit le coût, pas le seuil 0,15 (traces SYNTHÉTIQUES analytiques)", loc="left", fontsize=10, color=INK)
fig.tight_layout()
fig.savefig(f"{repo}/results/rsk-05/figure-F6-risque-retour.png", facecolor=fig.get_facecolor(), bbox_inches="tight")
