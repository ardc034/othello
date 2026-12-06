import csv
from collections import defaultdict
from pathlib import Path

import matplotlib.pyplot as plt

HERE = Path(__file__).resolve().parent
CSV_PATH = HERE / "learning_curve.csv"
OUT_PATH = HERE / "learning_curve.png"

# Fixed categorical order (blue, orange), plus a distinct marker per series so
# identity never relies on color alone.
STYLES = [("#257de0", "o"), ("#f47230", "s")]
TEXT = "#1f1f1f"
MUTED = "#6b6b6b"
GRID = "#e6e6e6"


def load(path):
    series = defaultdict(lambda: {"iter": [], "score": [], "ci": []})
    with open(path, newline="") as f:
        for row in csv.DictReader(f):
            s = series[row["opponent"]]
            s["iter"].append(int(row["iteration"]))
            s["score"].append(float(row["score"]))
            s["ci"].append(float(row["ci95"]))
    for s in series.values():  # make sure each series is in iteration order
        order = sorted(range(len(s["iter"])), key=s["iter"].__getitem__)
        for k in s:
            s[k] = [s[k][i] for i in order]
    return series


def main():
    series = load(CSV_PATH)

    fig, ax = plt.subplots(figsize=(9, 5.5), dpi=150)

    for (opp, s), (color, marker) in zip(series.items(), STYLES):
        lo = [max(0.0, v - c) for v, c in zip(s["score"], s["ci"])]
        hi = [min(1.0, v + c) for v, c in zip(s["score"], s["ci"])]
        ax.fill_between(s["iter"], lo, hi, color=color, alpha=0.15, linewidth=0)
        ax.plot(s["iter"], s["score"], color=color, linewidth=2,
                marker=marker, markersize=5, label=opp)
        ax.annotate(f"{s['score'][-1]:.2f}", (s["iter"][-1], s["score"][-1]),
                    xytext=(6, 0), textcoords="offset points",
                    va="center", fontsize=9, color=TEXT)

    ax.axhline(0.5, color=MUTED, linewidth=1, linestyle="--")
    ax.text(ax.get_xlim()[0], 0.51, " even (0.5)", fontsize=8, color=MUTED,
            va="bottom")

    ax.set_ylim(0, 1.05)
    ax.set_xlabel("Training iteration", color=TEXT)
    ax.set_ylabel("Score (win = 1, draw = 0.5)", color=TEXT)
    ax.set_title("Learning curve: score vs. opponents (shaded = 95% CI)",
                 color=TEXT, loc="left")

    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(MUTED)
    ax.tick_params(colors=MUTED)

    ax.legend(title="Opponent", frameon=False, loc="lower right")
    fig.tight_layout()
    fig.savefig(OUT_PATH)
    print(f"Saved {OUT_PATH}")
    plt.show()


if __name__ == "__main__":
    main()
