"""Draw the article charts from the measured results (results/*.json).

  docs/images/01_volume.png       pipeline time with and without the gate, by daily volume
  docs/images/02_duckdb_vs_pg.png the three blocking checks: DuckDB vs PostgreSQL

Palette validated with the dataviz validator (blue #3B6FB6, gold #C9A100; values are
written on every bar because gold is below 3:1 contrast on white).
"""

import csv
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "images"
BLUE, GOLD, INK, MUTED, GRID = "#3B6FB6", "#C9A100", "#1F2937", "#6B7280", "#E5E7EB"

plt.rcParams.update(
    {
        "font.family": "DejaVu Sans",
        "font.size": 12,
        "axes.edgecolor": GRID,
        "axes.labelcolor": MUTED,
        "xtick.color": MUTED,
        "ytick.color": MUTED,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.spines.left": False,
        "figure.dpi": 200,
    }
)


def grouped(ax, labels, a, b, names, colors, unit=" s"):
    x = range(len(labels))
    w = 0.36
    for offset, values, name, color in (
        (-w / 2 - 0.01, a, names[0], colors[0]),
        (w / 2 + 0.01, b, names[1], colors[1]),
    ):
        bars = ax.bar([i + offset for i in x], values, w, label=name, color=color, zorder=3)
        for bar, v in zip(bars, values):
            ax.text(
                bar.get_x() + bar.get_width() / 2,
                bar.get_height(),
                f"{v:.1f}{unit}",
                ha="center",
                va="bottom",
                fontsize=11,
                color=INK,
            )
    ax.set_xticks(list(x), labels)
    ax.yaxis.grid(True, color=GRID, zorder=0)
    ax.tick_params(axis="both", length=0)
    ax.legend(frameon=False, loc="upper left")


def save_data(name, header, rows):
    """Keep the exact numbers drawn in each chart next to the raw results."""
    folder = ROOT / "results" / "charts"
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / f"{name}.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def title(fig, text, sub):
    fig.text(0.06, 0.95, text, fontsize=16, fontweight="bold", color=INK, va="top")
    fig.text(0.06, 0.885, sub, fontsize=12, color=MUTED, va="top")


def volume_chart():
    bench = json.loads((ROOT / "results" / "benchmark.json").read_text(encoding="utf-8"))
    scales = bench["scales"]
    labels = [f"{s['rows'] / 1e6:.1f} M rows\n(x{s['scale']})" for s in scales]
    fig, ax = plt.subplots(figsize=(10, 5.6))
    fig.subplots_adjust(top=0.78, left=0.08, right=0.97, bottom=0.15)
    grouped(
        ax,
        labels,
        [s["without_gate"]["total_s"] for s in scales],
        [s["with_gate"]["total_s"] for s in scales],
        ["Without quality gate", "With DuckDB quality gate"],
        [BLUE, GOLD],
    )
    save_data(
        "01_volume",
        [
            "scale",
            "rows",
            "files_mb",
            "without_gate_total_s",
            "with_gate_total_s",
            "gate_s",
            "peak_memory_with_gate_mb",
        ],
        [
            [
                s["scale"],
                s["rows"],
                s["files_mb"],
                s["without_gate"]["total_s"],
                s["with_gate"]["total_s"],
                s["with_gate"]["gate_s"],
                s["with_gate"]["peak_memory_mb"],
            ]
            for s in scales
        ],
    )
    ax.set_ylabel("Pipeline duration (s, median of 3)")
    shares = [100 * s["with_gate"]["gate_s"] / s["with_gate"]["total_s"] for s in scales]
    title(
        fig,
        "What the quality gate costs",
        f"One business day, 450 stores. The 4 checks take {min(shares):.0f}–{max(shares):.0f} % of the run.",
    )
    fig.savefig(OUT / "01_volume.png", facecolor="white")


def duck_vs_pg_chart():
    cmp_ = json.loads((ROOT / "results" / "compare_postgres.json").read_text(encoding="utf-8"))
    labels = [f"{c['rows'] / 1e6:.1f} M rows" for c in cmp_]
    fig, ax = plt.subplots(figsize=(10, 5.6))
    fig.subplots_adjust(top=0.78, left=0.08, right=0.97, bottom=0.12)
    grouped(
        ax,
        labels,
        [c["total_postgres_indexed_s"] for c in cmp_],
        [c["total_duckdb_s"] for c in cmp_],
        ["PostgreSQL 17 (with 2 indexes)", "DuckDB 2.0 (in-process, no index)"],
        [BLUE, GOLD],
    )
    save_data(
        "02_duckdb_vs_pg",
        [
            "scale",
            "rows",
            "duckdb_s",
            "postgres_default_s",
            "postgres_indexed_s",
            "postgres_load_s",
            "postgres_index_build_s",
        ],
        [
            [
                c["scale"],
                c["rows"],
                c["total_duckdb_s"],
                c["total_postgres_default_s"],
                c["total_postgres_indexed_s"],
                c["postgres_load_s"],
                c["postgres_index_build_s"],
            ]
            for c in cmp_
        ],
    )
    ax.set_ylabel("3 blocking checks (s, median of 3)")
    title(fig, "Same checks, same data, two engines", "Missing files + duplicates + revenue reconciliation")
    fig.savefig(OUT / "02_duckdb_vs_pg.png", facecolor="white")


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    volume_chart()
    duck_vs_pg_chart()
    print("charts written to docs/images")
