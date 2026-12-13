"""Export every .drawio file of this folder to docs/images as SVG and high-resolution PNG.

Requires draw.io Desktop (winget install JGraph.Draw).
--force-device-scale-factor=1 prevents a cropped PNG when Windows display scaling is not 100 %.

Usage: python architecture/export_diagrams.py
"""

import os
import re
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "docs" / "images"
DRAWIO = Path(os.environ["LOCALAPPDATA"]) / "Programs" / "draw.io" / "draw.io.exe"


def drawio(*args):
    subprocess.run([str(DRAWIO), "--force-device-scale-factor=1", "--export", *map(str, args)],
                   check=True, capture_output=True)


def light_only(svg_file):
    """Keep the light colours only: the diagrams are meant for a white page."""
    text = svg_file.read_text(encoding="utf-8")
    text = re.sub(r'style="background: #FFFFFF;[^"]*"', 'style="background: #FFFFFF;"', text, count=1)
    text = re.sub(r"light-dark\(([^,]+),\s*[^)]+\)", r"\1", text)
    svg_file.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    for f in sorted(HERE.glob("*.drawio")):
        OUT.mkdir(parents=True, exist_ok=True)
        svg, png = OUT / f"{f.stem}.svg", OUT / f"{f.stem}.png"
        drawio("--format", "svg", "--embed-svg-images", "--border", 20, "--output", svg, f)
        light_only(svg)
        drawio("--format", "png", "--scale", 2, "--border", 20, "--output", png, f)
        print(f"exported {f.stem}")
