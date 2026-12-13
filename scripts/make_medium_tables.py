"""Render the article's tables as images for Medium (Medium's editor has no tables).

Reads the tables of article/article_en.md and writes docs/images/medium/table_XX.png (2x, white).
Usage: python scripts/make_medium_tables.py [en|fr]   (fr writes table_XX_fr.png from article_fr.md)
"""

import re
import textwrap
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "images" / "medium"
INK, MUTED, LINE, HEAD_BG = "#1F2937", "#6B7280", "#E5E7EB", "#F4F5F7"


def tables(md):
    """Return the markdown tables of the article, as lists of rows."""
    found, block = [], []
    for line in md.splitlines() + [""]:
        if line.startswith("|"):
            block.append(line)
        elif block:
            rows = [[c.strip() for c in r.strip("|").split("|")] for r in block if not re.match(r"^\|[-| ]+\|$", r)]
            found.append(rows)
            block = []
    return found


def clean(cell):
    return re.sub(r"\*\*|`", "", cell)


def bold_cells(rows):
    return [[("**" in c) for c in r] for r in rows]


def render(rows, path, wrap=34):
    bold = bold_cells(rows)
    rows = [[textwrap.wrap(clean(c), wrap) or [""] for c in r] for r in rows]
    ncol = len(rows[0])
    widths = [max(len(line) for r in rows for line in r[i]) + 3 for i in range(ncol)]
    heights = [0.68 * max(len(c) for c in r) + 0.32 for r in rows]
    total, line_h = sum(widths), 0.32
    fig = plt.figure(figsize=(0.105 * total, line_h * (sum(heights) + 0.6 * len(rows))), dpi=200)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, total)
    ax.set_ylim(sum(heights) + 0.6 * len(rows), 0)
    ax.axis("off")
    y = 0
    for r, row in enumerate(rows):
        h = heights[r] + 0.6
        if r == 0:
            ax.add_patch(plt.Rectangle((0, 0), total, h, color=HEAD_BG, zorder=0))
        x = 0
        for i, cell in enumerate(row):
            ax.text(
                x + 1,
                y + 0.3,
                "\n".join(cell),
                va="top",
                ha="left",
                fontsize=11.5,
                color=INK,
                linespacing=1.35,
                fontweight="bold" if r == 0 or bold[r][i] else "normal",
            )
            x += widths[i]
        y += h
        ax.plot([0, total], [y, y], color=INK if r == 0 else LINE, lw=1.2 if r == 0 else 0.8)
    fig.savefig(path, facecolor="white", bbox_inches="tight", pad_inches=0.15)
    plt.close(fig)


if __name__ == "__main__":
    import sys

    lang = sys.argv[1] if len(sys.argv) > 1 else "en"
    suffix = "" if lang == "en" else f"_{lang}"
    OUT.mkdir(parents=True, exist_ok=True)
    md = (ROOT / "article" / f"article_{lang}.md").read_text(encoding="utf-8")
    for n, rows in enumerate(tables(md), 1):
        render(rows, OUT / f"table_{n:02d}{suffix}.png")
        print(f"table_{n:02d}{suffix}.png  {rows[0]}")
