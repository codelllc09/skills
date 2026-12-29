"""Create an inline DrawingML chart linked to a real, embedded XLSX."""
from io import BytesIO
import json
import math
from zipfile import ZipFile

from lxml import etree as ET
import xlsxwriter

from package_io import REL, RID, relpath, parse
from review import W

C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
WP = "{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}"


def layout_defaults(chart):
    # Desktop Word can enable omitted flags when saving. Vary colors by
    # slice for pie charts, never by category for lines or bars.
    for group in chart.iter(C+"barChart", C+"lineChart", C+"pieChart"):
        if group.find(C+"varyColors") is None:
            group.find(C+"ser").addprevious(ET.Element(C+"varyColors", val="1" if group.tag == C+"pieChart" else "0"))
    for axis in chart.iter(C+"catAx", C+"valAx", C+"dateAx", C+"serAx"):
        if axis.find(C+"delete") is None:
            axis.find(C+"scaling").addnext(ET.Element(C+"delete", val="0"))
    for node in chart.iter(C+"title", C+"legend"):
        if node.find(C+"overlay") is None:
            i = next((i for i, n in enumerate(node) if n.tag in {C+"spPr", C+"txPr", C+"extLst"}), len(node))
            node.insert(i, ET.Element(C+"overlay", val="0"))
    for trend in chart.iter(C+"trendline"):
        for name in ("dispRSqr", "dispEq"):
            if trend.find(C+name) is None:
                later = {C+"trendlineLbl", C+"extLst"}
                if name == "dispRSqr":
                    later.add(C+"dispEq")
                i = next((i for i, n in enumerate(trend) if n.tag in later), len(trend))
                trend.insert(i, ET.Element(C+name, val="0"))


def source(data, *, chart):
    output = BytesIO()
    with xlsxwriter.Workbook(output, {"in_memory": True}) as book:
        sheet = book.add_worksheet("Data")
        graph = book.add_chart({"type": data.get("type", "column")}) if chart else None
        categories = data["categories"]
        for i, value in enumerate(categories, 1):
            sheet.write_string(i, 0, value)
        for j, (name, values) in enumerate(data["series"].items(), 1):
            sheet.write_string(0, j, name)
            for i, value in enumerate(values, 1):
                sheet.write_number(i, j, value)
            if graph:
                options = {"name": ["Data", 0, j], "categories": ["Data", 1, 0, len(categories), 0],
                           "values": ["Data", 1, j, len(categories), j]}
                if "labels" in data:
                    options["data_labels"] = {"value": True, "position": data["labels"]}
                if data.get("linear_trend") == name:
                    options["trendline"] = {"type": "linear"}
                graph.add_series(options)
        if graph:
            graph.set_title({"name": data["title"]})
            if "legend" in data:
                graph.set_legend({"none": True} if data["legend"] == "none" else {"position": data["legend"]})
            if data.get("minor_horizontal"):
                graph.set_y_axis({"minor_gridlines": {"visible": True}})
            sheet.insert_chart("D2", graph)
    return output.getvalue()


def chart(parts, anchor, path):
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    keys = {"title", "categories", "series", "type", "labels", "legend", "minor_horizontal", "linear_trend"}
    if (not isinstance(data, dict) or set(data) - keys
            or data.get("type", "column") not in ("column", "line", "bar", "pie")
            or not isinstance(data.get("title"), str) or not data["title"].strip()
            or not isinstance(data.get("categories"), list) or not 1 <= len(data["categories"]) <= 32000
            or not isinstance(data.get("series"), dict) or not 1 <= len(data["series"]) <= 255):
        raise ValueError("expected a chart title, category list and named series")
    kind = data.get("type", "column")
    positions = ("center", "outside_end") if kind in ("column", "bar", "pie") else ("center", "above", "below")
    if ("labels" in data and data["labels"] not in positions
            or "legend" in data and data["legend"] not in ("none", "left", "right", "top", "bottom")
            or "minor_horizontal" in data and (kind in ("bar", "pie") or type(data["minor_horizontal"]) is not bool)
            or "linear_trend" in data and (kind == "pie" or not isinstance(data["linear_trend"], str)
                                          or data["linear_trend"] not in data["series"] or len(data["categories"]) < 2)):
        raise ValueError("invalid chart labels, legend, gridline setting or trendline series")
    labels = [data["title"], *data["categories"], *data["series"]]
    if not all(isinstance(s, str) and s.strip() and len(s) <= 255 and not s.startswith("=") for s in labels):
        raise ValueError("expected short literal labels")
    for values in data["series"].values():
        if (not isinstance(values, list) or len(values) != len(data["categories"]) or
                not all(type(v) in (float, int) and math.isfinite(v) for v in values)):
            raise ValueError("each category needs one finite number per series")
    if data.get("type") == "pie":
        values = next(iter(data["series"].values()))
        if len(data["series"]) != 1 or min(values) < 0 or max(values) == 0:
            raise ValueError("pie charts require one nonnegative series with a positive total")
    with ZipFile(BytesIO(source(data, chart=True))) as rendered:
        node = parse(rendered.read("xl/charts/chart1.xml"))
    layout_defaults(node)
    # Some importers interpolate curves if the smoothing setting is absent.
    if kind == "line":
        for series in node.iter(C+"ser"):
            if series.find(C+"smooth") is None:
                series.append(ET.Element(C+"smooth", val="0"))
    # Some chart writers omit default positions. Keep requested positions explicit.
    if "labels" in data:
        position = {"center": "ctr", "outside_end": "outEnd", "above": "t", "below": "b"}[data["labels"]]
        for labels in node.iter(C+"dLbls"):
            if labels.find(C+"dLblPos") is None:
                labels.insert(0, ET.Element(C+"dLblPos", val=position))
    external = ET.Element(C+"externalData", {RID+"id": "rId1"})
    ET.SubElement(external, C+"autoUpdate", val="0")
    index = next((i for i, n in enumerate(node) if n.tag in (C+"printSettings", C+"userShapes", C+"extLst")), len(node))
    node.insert(index, external)
    names = set(parts.package.namelist())
    i = 1
    while True:
        name, embedded = f"word/charts/chart{i}.xml", f"word/embeddings/data{i}.xlsx"
        if not {name, relpath(name), embedded} & names:
            break
        i += 1
    parts.create(name, "application/vnd.openxmlformats-officedocument.drawingml.chart+xml", node)
    parts.create(embedded, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", source(data, chart=False))
    rels = ET.Element(REL+"Relationships", nsmap={None: REL[1:-1]})
    ET.SubElement(rels, REL+"Relationship", Id="rId1", Type=RID[1:-1]+"/package",
                  Target=f"../embeddings/data{i}.xlsx")
    parts.changes[relpath(name)] = rels
    rid = parts.link("chart", name)
    para = ET.Element(W+"p")
    anchor.addnext(para)
    drawing = ET.SubElement(ET.SubElement(para, W+"r"), W+"drawing")
    inline = ET.SubElement(drawing, WP+"inline", nsmap={"wp": WP[1:-1], "a": A[1:-1], "c": C[1:-1]})
    ET.SubElement(inline, WP+"extent", cx="4572000", cy="2514600")
    previous = [int(p.get("id")) for p in parts.doc.iter(WP+"docPr")]
    ET.SubElement(inline, WP+"docPr", id=str(max([0, *previous])+1), name=data["title"], descr=data["title"])
    graphic = ET.SubElement(ET.SubElement(inline, A+"graphic"), A+"graphicData", uri=C[1:-1])
    ET.SubElement(graphic, C+"chart", {RID+"id": rid})
    return {"chart": name, "workbook": embedded}
