"""Build the four draw.io diagrams of the article with one shared visual charter.

Colour code
  blue    processing and applications
  yellow  DuckDB checks
  green   validated flows
  red     anomalies and blocking

Output: 01_existing_architecture.drawio ... 04_incident_recovery.drawio (editable in app.diagrams.net)
Export: python architecture/export_diagrams.py  (SVG + high-resolution PNG in docs/images)
"""

import base64
import re
from pathlib import Path
from xml.sax.saxutils import escape

HERE = Path(__file__).resolve().parent
LOGOS = HERE / "logos"

C = {
    "blue": ("#EAF2FF", "#3B6FB6"),
    "yellow": ("#FFF4CC", "#C9A100"),
    "green": ("#E7F6EC", "#2E9E4F"),
    "red": ("#FDECEC", "#D64545"),
    "grey": ("#F4F5F7", "#9AA3AF"),
}
TEXT = "#1F2937"
MUTED = "#6B7280"
FONT = "fontFamily=Helvetica;"

LOGO_COLOR = {
    "duckdb": "#000000",
    "postgresql": "#4169E1",
    "apacheairflow": "#017CEE",
    "apacheparquet": "#50ABF1",
}
POWER_BI = "img/lib/azure2/analytics/Power_BI_Embedded.svg"  # Microsoft icon shipped with draw.io


def logo_uri(name):
    svg = (LOGOS / f"{name}.svg").read_text(encoding="utf-8")
    svg = re.sub(r"<title>.*?</title>", "", svg)
    svg = svg.replace("<path ", f'<path fill="{LOGO_COLOR[name]}" ', 1)
    svg = svg.replace("<svg ", '<svg width="96" height="96" ', 1)  # explicit size: needed for scaled PNG export
    return "data:image/svg+xml," + base64.b64encode(svg.encode()).decode()


class Diagram:
    def __init__(self, name, width, height):
        self.name, self.width, self.height = name, width, height
        self.cells = []
        self.n = 1

    def _id(self):
        self.n += 1
        return f"c{self.n}"

    def add(self, xml):
        self.cells.append(xml)

    def text(self, x, y, w, h, html, size=14, color=TEXT, align="left", bold=False):
        cid = self._id()
        style = (
            f"text;html=1;whiteSpace=wrap;{FONT}fontSize={size};fontColor={color};align={align};"
            f"verticalAlign=middle;strokeColor=none;fillColor=none;{'fontStyle=1;' if bold else ''}"
        )
        self.add(
            f'<mxCell id="{cid}" value="{escape(html)}" style="{style}" vertex="1" parent="1">'
            f'<mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry"/></mxCell>'
        )
        return cid

    def box(self, x, y, w, h, title, sub="", color="blue", logo=None, image=None, dashed=False):
        fill, stroke = C[color]
        cid = self._id()
        label = f"<b>{title}</b>" + (f"<br><font style='font-size:12px' color='{MUTED}'>{sub}</font>" if sub else "")
        icon = logo or image
        valign = "bottom;spacingBottom=14;" if icon else "middle;"
        style = (
            f"rounded=1;arcSize=10;whiteSpace=wrap;html=1;{FONT}fontSize=15;fontColor={TEXT};"
            f"fillColor={fill};strokeColor={stroke};strokeWidth=2;verticalAlign={valign}"
            f"{'dashed=1;dashPattern=6 4;' if dashed else ''}"
        )
        self.add(
            f'<mxCell id="{cid}" value="{escape(label)}" style="{style}" vertex="1" parent="1">'
            f'<mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry"/></mxCell>'
        )
        if icon:
            size = 40
            src = logo_uri(logo) if logo else image
            iid = self._id()
            self.add(
                f'<mxCell id="{iid}" value="" style="shape=image;html=1;imageAspect=1;aspect=fixed;'
                f'image={src};" vertex="1" parent="1"><mxGeometry x="{x + (w - size) / 2}" '
                f'y="{y + 18}" width="{size}" height="{size}" as="geometry"/></mxCell>'
            )
        return cid

    def diamond(self, x, y, w, h, label, color="blue"):
        fill, stroke = C[color]
        cid = self._id()
        style = (
            f"rhombus;whiteSpace=wrap;html=1;{FONT}fontSize=14;fontColor={TEXT};fillColor={fill};"
            f"strokeColor={stroke};strokeWidth=2;"
        )
        self.add(
            f'<mxCell id="{cid}" value="{escape(label)}" style="{style}" vertex="1" parent="1">'
            f'<mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry"/></mxCell>'
        )
        return cid

    def arrow(self, src, dst, color="#6B7280", label="", dashed=False, exit=None, entry=None, width=2, points=()):
        cid = self._id()
        style = (
            f"edgeStyle=orthogonalEdgeStyle;rounded=1;html=1;{FONT}fontSize=13;fontStyle=1;"
            f"strokeColor={color};fontColor={color};strokeWidth={width};endArrow=block;endFill=1;"
            f"labelBackgroundColor=#FFFFFF;{'dashed=1;' if dashed else ''}"
        )
        if exit:
            style += f"exitX={exit[0]};exitY={exit[1]};exitDx=0;exitDy=0;"
        if entry:
            style += f"entryX={entry[0]};entryY={entry[1]};entryDx=0;entryDy=0;"
        pts = "".join(f'<mxPoint x="{px}" y="{py}"/>' for px, py in points)
        geo = (
            f'<mxGeometry relative="1" as="geometry"><Array as="points">{pts}</Array></mxGeometry>'
            if pts
            else '<mxGeometry relative="1" as="geometry"/>'
        )
        self.add(
            f'<mxCell id="{cid}" value="{escape(label)}" style="{style}" edge="1" parent="1" '
            f'source="{src}" target="{dst}">{geo}</mxCell>'
        )
        return cid

    def step(self, cx, cy, number, color="#1F2937"):
        """Numbered circle placed above an arrow."""
        cid = self._id()
        style = (
            f"ellipse;whiteSpace=wrap;html=1;{FONT}fontSize=13;fontStyle=1;fontColor=#FFFFFF;"
            f"fillColor={color};strokeColor=none;"
        )
        self.add(
            f'<mxCell id="{cid}" value="{number}" style="{style}" vertex="1" parent="1">'
            f'<mxGeometry x="{cx - 13}" y="{cy - 13}" width="26" height="26" as="geometry"/></mxCell>'
        )

    def header(self, number, title, subtitle):
        self.text(40, 24, self.width - 80, 34, f"{number} — {title}", size=24, bold=True)
        self.text(40, 58, self.width - 80, 24, subtitle, size=15, color=MUTED)

    def save(self):
        body = "".join(self.cells)
        xml = (
            f'<mxfile host="app.diagrams.net"><diagram id="{self.name}" name="{self.name}">'
            f'<mxGraphModel dx="1200" dy="800" grid="0" gridSize="10" guides="1" tooltips="1" connect="1" '
            f'arrows="1" fold="1" page="1" pageScale="1" pageWidth="{self.width}" pageHeight="{self.height}" '
            f'background="#FFFFFF" math="0" shadow="0"><root><mxCell id="0"/><mxCell id="1" parent="0"/>'
            f"{body}</root></mxGraphModel></diagram></mxfile>"
        )
        (HERE / f"{self.name}.drawio").write_text(xml, encoding="utf-8")
        print("written", self.name)


def bi_layer(d, x, y, w, h):
    """Decision layer: the quality gate does not depend on the BI tool; Power BI is the target tool."""
    group = d.box(x, y, w, h, "", color="blue")
    d.text(x + 16, y + 6, w - 32, 24, "Decision layer · Data Visualization", size=13, color=MUTED, bold=True)
    bx, by, bw, bh = x + 60, y + 34, w - 120, h - 46
    d.box(bx, by, bw, bh, "Power BI", "target tool", color="blue")
    icon = d._id()
    d.add(
        f'<mxCell id="{icon}" value="" style="shape=image;html=1;imageAspect=1;aspect=fixed;image={POWER_BI};" '
        f'vertex="1" parent="1"><mxGeometry x="{bx + 28}" y="{by + (bh - 44) / 2}" width="44" height="44" '
        f'as="geometry"/></mxCell>'
    )
    return group


# ----------------------------------------------------------------------------- 01


def existing():
    d = Diagram("01_existing_architecture", 1500, 480)
    d.header("01", "Existing architecture", "Files go straight from the stores to the decision layer")
    y, h, w = 170, 130, 230
    stores = d.box(40, y, w, h, "450 stores", "sales file + closing report, daily", logo="apacheparquet")
    airflow = d.box(380, y, w, h, "Airflow", "load the files", logo="apacheairflow")
    pg = d.box(720, y, w, h, "PostgreSQL", "sales tables", logo="postgresql")
    bi = bi_layer(d, 1060, y - 10, 400, h + 20)
    for i, (a, b, x) in enumerate([(stores, airflow, 325), (airflow, pg, 665), (pg, bi, 1005)], 1):
        d.arrow(a, b)
        d.step(x, y - 22, i)
    d.text(
        380, y + h + 18, w, 26, "&#10003; every task is green", size=14, color=C["green"][1], align="center", bold=True
    )
    d.text(
        1060,
        y + h + 18,
        400,
        26,
        "&#10007; the revenue shown can be wrong",
        size=14,
        color=C["red"][1],
        align="center",
        bold=True,
    )
    d.text(
        40,
        370,
        1420,
        40,
        "No quality gate — a missing or duplicated store file reaches the KPIs unnoticed",
        size=20,
        color=C["red"][1],
        align="center",
        bold=True,
    )
    d.save()


# ----------------------------------------------------------------------------- 02


def target():
    d = Diagram("02_target_architecture", 1700, 640)
    d.header("02", "Target architecture", "DuckDB checks the files before anything is published")
    y, h = 200, 130
    stores = d.box(40, y, 200, h, "450 stores", "CSV / Parquet + closing reports", logo="apacheparquet")
    airflow = d.box(320, y, 200, h, "Airflow", "orchestrates the run", logo="apacheairflow")

    # DuckDB group: bronze -> silver -> checks
    gx, gw = 600, 640
    d.box(gx, y - 50, gw, h + 100, "", color="yellow", dashed=True)
    d.text(gx + 20, y - 44, 400, 26, "DuckDB Quality Gate", size=16, bold=True, color="#8A6D00")
    duck_logo = d._id()
    d.add(
        f'<mxCell id="{duck_logo}" value="" style="shape=image;html=1;imageAspect=1;aspect=fixed;'
        f'image={logo_uri("duckdb")};" vertex="1" parent="1"><mxGeometry x="{gx + gw - 52}" y="{y - 42}" '
        f'width="32" height="32" as="geometry"/></mxCell>'
    )
    bw = 180
    bronze = d.box(gx + 20, y + 10, bw, h - 20, "Bronze", "raw lines + file name", color="yellow")
    silver = d.box(gx + 230, y + 10, bw, h - 20, "Silver", "typed, validated", color="yellow")
    checks = d.box(gx + 440, y + 10, bw, h - 20, "4 checks", "Go / No Go", color="yellow")
    d.arrow(bronze, silver, color="#8A6D00")
    d.arrow(silver, checks, color="#8A6D00")

    pg = d.box(1320, y, 200, h, "PostgreSQL", "gold, run journal, freshness", logo="postgresql")
    bi = bi_layer(d, 1320 - 10, 420, 400, 150)

    d.arrow(stores, airflow)
    d.step(280, y - 22, 1)
    d.arrow(airflow, bronze, entry=(0, 0.5))
    d.step(560, y - 22, 2)
    d.arrow(checks, pg, color=C["green"][1], label="GO", width=3)
    d.step(1280, y - 22, 3, C["green"][1])
    d.arrow(pg, bi, color=C["green"][1], width=3)
    d.step(1450, 380, 4, C["green"][1])

    blocked = d.box(gx + 400, 470, 260, 100, "NO GO", "publication blocked, last certified version kept", color="red")
    d.arrow(checks, blocked, color=C["red"][1], label="", width=3)
    d.text(
        40,
        470,
        520,
        100,
        "<b>Responsibilities</b><br>Airflow: when and in which order<br>DuckDB: is the data right?<br>"
        "PostgreSQL: what the decision layer may read",
        size=14,
        color=MUTED,
    )
    d.save()


# ----------------------------------------------------------------------------- 03


def workflow():
    d = Diagram("03_quality_gate_workflow", 1500, 820)
    d.header("03", "Quality gate workflow", "Three blocking checks, one business alert, one decision")
    checks = d.box(
        550,
        120,
        400,
        150,
        "DuckDB checks",
        "1 · files received (sales + closing report)<br>2 · duplicates (store, ticket, line)<br>"
        "3 · reconciliation, both ways (blocking)<br>4 · sales trend vs last 4 weeks (alert)",
        color="yellow",
    )
    blocking = d.diamond(600, 320, 300, 130, "Blocking check<br>failed?")
    trend = d.diamond(600, 520, 300, 130, "Sales unusually<br>low?")
    nogo = d.box(1080, 330, 340, 110, "NO GO", "block publication + log + alert the data team", color="red")
    go = d.box(80, 530, 340, 110, "GO", "publish the KPIs", color="green")
    alert = d.box(1080, 530, 340, 110, "GO + business alert", "publish, and warn the business", color="green")
    d.arrow(checks, blocking)
    d.arrow(blocking, nogo, color=C["red"][1], label="yes")
    d.arrow(blocking, trend, label="no")
    d.arrow(trend, go, color=C["green"][1], label="no")
    d.arrow(trend, alert, color=C["green"][1], label="yes")
    journal = d.box(
        550, 700, 400, 80, "Run journal (PostgreSQL)", "every decision and every check is logged", color="grey"
    )
    grey = "#9AA3AF"
    d.arrow(go, journal, color=grey, dashed=True, exit=(0.5, 1), entry=(0, 0.5), points=[(250, 740)])
    d.arrow(alert, journal, color=grey, dashed=True, exit=(0.06, 1), entry=(1, 0.35), points=[(1100, 728)])
    d.arrow(nogo, journal, color=grey, dashed=True, exit=(1, 0.5), entry=(1, 0.75), points=[(1460, 385), (1460, 760)])
    d.text(
        80,
        440,
        340,
        60,
        "Lab: clean day, incl. a store with zero sales &#8594; GO",
        size=14,
        color=C["green"][1],
        align="center",
        bold=True,
    )
    d.text(
        1080,
        450,
        340,
        60,
        "Lab: missing files, file sent twice &#8594; NO GO",
        size=14,
        color=C["red"][1],
        align="center",
        bold=True,
    )
    d.text(
        1080,
        650,
        340,
        40,
        "Lab: France &#8722;30 % &#8594; GO + alert",
        size=14,
        color=C["green"][1],
        align="center",
        bold=True,
    )
    d.save()


# ----------------------------------------------------------------------------- 04


def recovery():
    d = Diagram("04_incident_recovery", 1500, 460)
    d.header("04", "Incident and recovery", "Fix the source, replay the day, publish once it is right")
    y, h, w = 160, 130, 260
    inc = d.box(40, y, w, h, "Incident", "NO GO: store S053 sent nothing", color="red")
    fix = d.box(410, y, w, h, "Correction", "the store resends its files", color="blue")
    rep = d.box(
        780, y, w, h, "Replay", "clear the Airflow run of that business date", color="blue", logo="apacheairflow"
    )
    ok = d.box(1150, y, w, h, "Validation", "GO: the day is published, replay-safe", color="green")
    for i, (a, b, x) in enumerate([(inc, fix, 355), (fix, rep, 725), (rep, ok, 1095)], 1):
        d.arrow(a, b, color=C["green"][1] if i == 3 else "#6B7280")
        d.step(x, y - 22, i)
    d.box(
        40,
        340,
        1370,
        70,
        "Meanwhile, the decision layer keeps the last certified version",
        "gold is never overwritten by a NO GO run; the freshness view reports &#8220;certified through 30 Nov&#8221;",
        color="grey",
    )
    d.save()


if __name__ == "__main__":
    existing()
    target()
    workflow()
    recovery()
