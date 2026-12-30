"""Edit a Word chart's visible elements, switch series, or change a checked numeric source."""
import argparse
from copy import deepcopy
from decimal import Decimal
import json
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from lxml import etree as ET
from chart_edit import C, inspect, unique_links
from formatting import rgb, units
from package_io import relpath, save, target, xml
from native import Parts
from sections import require_untracked, settings

A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
CS = "{http://schemas.microsoft.com/office/drawing/2012/chartStyle}"
LINE = C+"lineChart"
BAR = C+"barChart"
POSITIONS = {"left": "l", "right": "r", "bottom": "b", "top": "t"}
TREND = {"linear": "linear", "exponential": "exp", "moving-average": "movingAvg"}


def child(parent, tag, follows="", value=None):
    matches = parent.findall(C+tag)
    if len(matches) > 1:
        raise ValueError("ambiguous chart element: "+tag)
    if matches:
        node = matches[0]
    else:
        node = ET.Element(C+tag)
        previous = {C+k for k in follows.split()}
        pos = max((i+1 for i, e in enumerate(parent) if e.tag in previous), default=0)
        parent.insert(pos, node)
    if value is not None:
        node.set("val", str(value))
    return node


def series_name(series):
    tx = series.find(C+"tx")
    values = list(tx.iter(C+"v")) if tx is not None else []
    return values[0].text if len(values) == 1 else None


def title(chart, value, overlay):
    if not value.strip() or any(c in value for c in "\r\n\t"):
        raise ValueError("choose a one-line title")
    label = child(chart, "title")
    tx = child(label, "tx")
    if len(tx):
        runs = list(tx.iter(A+"t"))
        if len(runs) != 1 or next(tx.iter(A+"fld", A+"br", C+"strRef"), None) is not None:
            raise ValueError("keep linked or multi-run titles intact")
        runs[0].text = value
    else:
        rich = ET.SubElement(tx, C+"rich")
        ET.SubElement(rich, A+"bodyPr")
        ET.SubElement(rich, A+"lstStyle")
        run = ET.SubElement(ET.SubElement(rich, A+"p"), A+"r")
        ET.SubElement(run, A+"t").text = value
    child(label, "overlay", "tx layout", int(overlay))
    child(chart, "autoTitleDeleted", "title", 0)


def labels(group, where):
    if group.tag != BAR and where == "outside-end":
        raise ValueError("outside-end labels require bars or columns")
    if where == "outside-end" and group.find(C+"grouping").get("val") != "clustered":
        raise ValueError("outside-end labels require clustered bars or columns")
    if group.findall(C+"ser/"+C+"dLbls"):
        raise ValueError("per-series labels override the group")
    label = child(group, "dLbls", "barDir grouping varyColors ser")
    if label.find(C+"dLbl") is not None:
        raise ValueError("individual label overrides present")
    deleted = label.find(C+"delete")
    if deleted is not None:
        label.remove(deleted)
    child(label, "dLblPos", "numFmt spPr txPr", "ctr" if where == "center" else "outEnd")
    child(label, "showVal", "numFmt spPr txPr dLblPos showLegendKey", 1)


def gridlines(plot, group, requests, color):
    # A right-hand value axis belongs to another group. Follow the first group's axis references.
    ids = {node.get("val") for node in group.findall(C+"axId")}
    axes = [e for e in plot if e.tag in (C+"catAx", C+"dateAx", C+"valAx")
            and e.find(C+"axId") is not None and e.find(C+"axId").get("val") in ids]
    if len(ids) != 2 or len(axes) != 2 or any(a.find(C+"crossAx").get("val") not in ids for a in axes):
        raise ValueError("expected a primary axis pair")
    for request in requests:
        size, direction = request.split("-")
        side = ("l", "r") if direction == "horizontal" else ("t", "b")
        axis, = [e for e in axes if e.find(C+"axPos").get("val") in side]
        rule = child(axis, size+"Gridlines", "axId scaling delete axPos"+(" majorGridlines" if size == "minor" else ""))
        if rule.find(C+"spPr/"+A+"ln/"+A+"noFill") is not None:
            raise ValueError("a hidden gridline style requires an explicit override")
        if color:
            solid(line_style(child(rule, "spPr")), ET.Element(A+"srgbClr", val=rgb(color)))


def axis_visibility(plot, hide, show):
    for side in set(hide + show):
        if side in hide and side in show:
            raise ValueError("cannot both hide and show the same axis")
        matches = [a for a in plot if a.tag in (C+"catAx", C+"dateAx", C+"valAx")
                   and a.find(C+"axPos").get("val") == POSITIONS[side]]
        if len(matches) != 1:
            raise ValueError("expected a single axis at "+side)
        child(matches[0], "delete", "axId scaling", int(side in hide))


def line_elements(groups, args):
    if not (args.drop_lines or args.high_low_lines or args.up_down_bars):
        return
    if len(groups) != 1 or groups[0].tag != LINE:
        raise ValueError("choose one 2D line chart")
    group = groups[0]
    if (args.high_low_lines or args.up_down_bars) and len(group.findall(C+"ser")) < 2:
        raise ValueError("choose two or more series")
    order = "grouping varyColors ser dLbls"
    for enabled, key, prior in ((args.drop_lines, "dropLines", order),
                                (args.high_low_lines, "hiLowLines", order+" dropLines")):
        if enabled:
            lines = child(group, key, prior)
            if lines.find(C+"spPr") is None:
                stroke = ET.SubElement(child(lines, "spPr"), A+"ln", w="9525")
                ET.SubElement(ET.SubElement(stroke, A+"solidFill"), A+"srgbClr", val="64748B")
    if args.up_down_bars:
        bars = child(group, "upDownBars", order+" dropLines hiLowLines")
        if bars.find(C+"gapWidth") is None:
            child(bars, "gapWidth", value=150)
        for tag, color in (("upBars", "FFFFFF"), ("downBars", "475569")):
            bar = child(bars, tag, "gapWidth" if tag == "upBars" else "gapWidth upBars")
            if bar.find(C+"spPr") is None:
                props = child(bar, "spPr")
                ET.SubElement(ET.SubElement(props, A+"solidFill"), A+"srgbClr", val=color)
                line = ET.SubElement(props, A+"ln", w="9525")
                ET.SubElement(ET.SubElement(line, A+"solidFill"), A+"srgbClr", val="475569")


def line_style(props):
    line = props.find(A+"ln")
    if line is None:
        line = ET.Element(A+"ln")
        after = {A+k for k in "xfrm prstGeom custGeom noFill solidFill gradFill blipFill pattFill grpFill".split()}
        props.insert(max((i+1 for i, e in enumerate(props) if e.tag in after), default=0), line)
    return line


def solid(parent, color):
    if next(parent.iterchildren(A+"blipFill", A+"grpFill"), None) is not None:
        raise ValueError("a picture or group fill requires separate review")
    for e in list(parent):
        if e.tag in (A+"solidFill", A+"noFill", A+"pattFill", A+"gradFill"):
            parent.remove(e)
    fill = ET.Element(A+"solidFill")
    fill.append(color)
    after = {A+k for k in ("xfrm", "prstGeom", "custGeom")}
    parent.insert(max((i+1 for i, e in enumerate(parent) if e.tag in after), default=0), fill)


def outline(series, args):
    if series.find(C+"dPt") is not None:
        raise ValueError("point formatting may override the outline")
    line = line_style(child(series, "spPr", "idx order tx"))
    if args.outline is not None:
        solid(line, ET.Element(A+"srgbClr", val=rgb(args.outline)))
    if args.line_pt is not None:
        line.set("w", str(units(args.line_pt, 12700, 1584, positive=True)))
    if args.dash:
        for node in list(line.iterchildren(A+"prstDash", A+"custDash")):
            line.remove(node)
        fills = {A+k for k in ("solidFill", "noFill", "pattFill", "gradFill")}
        index = max((i+1 for i, e in enumerate(line) if e.tag in fills), default=0)
        line.insert(index, ET.Element(A+"prstDash", val=args.dash))


def monochrome(package, path, root, palette):
    """Use the chart's theme slots for both the series and its private Office color style."""
    plot = root.find(C+"chart/"+C+"plotArea")
    series = list(plot.iter(C+"ser"))
    indexes = [int(s.find(C+"idx").get("val")) for s in series]
    if (sorted(indexes) != list(range(len(series))) or
            any(n.get("val", "1") not in ("0", "false", "off") for n in plot.iter(C+"varyColors"))):
        raise ValueError("choose continuous, distinct series indices without per-point coloring")
    colors = []
    for i in range(len(series)):
        color = ET.Element(A+"schemeClr", val=palette)
        # Distinct shades of the same theme color, darkest first. No dependency on a gallery ID.
        if palette == "dk1":
            shift = 12000+round(50000*i/max(1, len(series)-1))
        else:
            shift = round(65000*i/(len(series)-1))-25000 if len(series) > 1 else 0
        if shift:
            ET.SubElement(color, A+"lumMod", val=str(100000-abs(shift)))
            if shift > 0:
                ET.SubElement(color, A+"lumOff", val=str(shift))
        colors.append(color)
    for s, i in zip(series, indexes):
        if (s.find(C+"dPt") is not None or s.find(C+"pictureOptions") is not None
                or s.find(C+"marker/"+C+"spPr") is not None):
            raise ValueError("resolve custom points, pictures or markers before recoloring")
        props = child(s, "spPr", "idx order tx")
        solid(line_style(props) if s.getparent().tag == LINE else props, deepcopy(colors[i]))
    name = relpath(path)
    if name not in package.namelist():
        return {}
    links = [r for r in xml(package, name) if r.get("Type", "").endswith("/chartColorStyle")]
    if not links:
        return {}
    if len(links) != 1 or links[0].get("TargetMode", "Internal") != "Internal":
        raise ValueError("expected a single local chart color style")
    color_path = target(path, links[0].get("Target", ""))
    unique_links(package, [color_path])
    style = xml(package, color_path)
    if style.tag != CS+"colorStyle" or any(e.tag not in {A+"schemeClr", A+"srgbClr", CS+"variation"} for e in style):
        raise ValueError("unsupported chart color style")
    style.attrib.pop("id", None)
    style.set("meth", "cycle")
    style[:] = colors
    return {color_path: style}


def trend(series, kind, period):
    if series.find(C+"trendline") is not None:
        raise ValueError("inspect existing trendlines before adding another")
    grouping = series.getparent().find(C+"grouping")
    if grouping is None or grouping.get("val") not in ("clustered", "standard"):
        raise ValueError("expected an unstacked series")
    values = [Decimal(v.text) for v in series.findall(C+"val//"+C+"v")]
    if len(values) < 2 or not all(n.is_finite() for n in values) or (kind == "exponential" and min(values) <= 0):
        raise ValueError("expected two or more values, all positive for an exponential fit")
    line = child(series, "trendline", "idx order tx spPr invertIfNegative pictureOptions marker dPt dLbls")
    child(line, "trendlineType", value=TREND[kind])
    if kind == "moving-average":
        n = 2 if period is None else period
        if not 2 <= n < len(values):
            raise ValueError("choose a period from two to one less than the point count")
        child(line, "period", "trendlineType", n)
    # Omitted flags can render an unrequested equation over the plotted series.
    for key in ("dispRSqr", "dispEq"):
        ET.SubElement(line, C+key, val="0")


def edit(root, args):
    chart = root.find(C+"chart")
    plot = chart.find(C+"plotArea")
    groups = [g for g in plot if g.find(C+"ser") is not None]
    if not groups or any(g.tag not in (BAR, LINE) for g in groups) or chart.find(C+"view3D") is not None:
        raise ValueError("choose a standard 2D bar, column or line chart")
    if args.overlay and not args.title:
        raise ValueError("--overlay requires --title")
    if args.period is not None and args.trend != "moving-average":
        raise ValueError("--period requires a moving average")
    if args.title is not None:
        title(chart, args.title, args.overlay)
    if args.legend:
        legend = child(chart, "legend", "plotArea")
        if legend.find(C+"layout/"+C+"manualLayout") is not None:
            raise ValueError("manual legend layout requires review")
        child(legend, "legendPos", value=POSITIONS[args.legend])
        child(legend, "overlay", "legendPos legendEntry layout", 0)
    if args.labels:
        for group in groups:
            labels(group, args.labels)
    if args.table:
        table = child(plot, "dTable", "catAx dateAx valAx serAx")
        prior = ""
        for key in ("showHorzBorder", "showVertBorder", "showOutline", "showKeys"):
            child(table, key, prior, 1 if key != "showKeys" else int(args.table == "keys"))
            prior += " "+key
    if args.grid_color is not None and not args.grid:
        raise ValueError("--grid-color requires --grid")
    if args.grid:
        gridlines(plot, groups[0], args.grid, args.grid_color)
    axis_visibility(plot, args.hide_axis, args.show_axis)
    line_elements(groups, args)
    stroke = args.outline is not None or args.line_pt is not None or args.dash
    if bool(args.series) != bool(stroke or args.trend):
        raise ValueError("choose --series with a line or trend option")
    if args.monochrome and (args.reset_series or args.outline is not None):
        raise ValueError("use one color operation at a time")
    if args.reset_series:
        if args.series:
            raise ValueError("choose reset or a specific series edit")
        for item in plot.iter(C+"ser"):
            if next(item.iter(C+"dPt", C+"pictureOptions", C+"marker"), None) is not None:
                raise ValueError("point, marker or picture overrides require separate review")
            for shape in item.findall(C+"spPr"):
                item.remove(shape)
    if args.series:
        matches = [e for e in plot.iter(C+"ser") if series_name(e) == args.series]
        if len(matches) != 1:
            raise ValueError("select exactly one series by its current name")
        if stroke:
            outline(matches[0], args)
        if args.trend:
            trend(matches[0], args.trend, args.period)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    actions = p.add_subparsers(dest="mode", required=True)
    show = actions.add_parser("list")
    fmt = actions.add_parser("edit")
    rotate = actions.add_parser("switch", help="switch row/column series of a rectangular data table")
    number = actions.add_parser("set", help="edit a numeric chart value and check its embedded workbook")
    for cmd in (show, fmt, rotate, number):
        cmd.add_argument("source", type=Path)
    for cmd in (fmt, rotate, number):
        cmd.add_argument("output", type=Path)
        cmd.add_argument("chart", help="chart part shown by list")
    number.add_argument("cell", help="e.g. Data!B2")
    number.add_argument("value", type=Decimal)
    fmt.add_argument("--title")
    fmt.add_argument("--legend", choices=POSITIONS)
    for name in ("hide-axis", "show-axis"):
        fmt.add_argument("--"+name, action="append", choices=POSITIONS, default=[])
    fmt.add_argument("--labels", choices=("center", "outside-end"))
    fmt.add_argument("--table", choices=("plain", "keys"))
    fmt.add_argument("--grid", action="append", choices=[a+"-"+b for a in ("major", "minor")
                                                         for b in ("horizontal", "vertical")])
    for name in ("overlay", "drop-lines", "high-low-lines", "up-down-bars", "reset-series"):
        fmt.add_argument("--"+name, action="store_true")
    fmt.add_argument("--series")
    fmt.add_argument("--outline")
    fmt.add_argument("--line-pt", help="line width in points")
    fmt.add_argument("--dash", choices=("solid", "dot", "dash", "dashDot", "lgDash"))
    fmt.add_argument("--grid-color", type=rgb)
    fmt.add_argument("--monochrome", choices=["dk1", *(f"accent{i}" for i in range(1, 7))])
    fmt.add_argument("--trend", choices=TREND)
    fmt.add_argument("--period", type=int)
    args = p.parse_args()
    with ZipFile(args.source) as package:
        if "word/document.xml" not in package.namelist():
            raise ValueError("expected a Word document")
        charts = {e["chart"]: e for e in inspect(package) if e["chart"].startswith("word/charts/")}
        if args.mode == "list":
            for name, info in charts.items():
                info["series"] = [series_name(s) for s in xml(package, name).iter(C+"ser")]
                print(json.dumps(info, ensure_ascii=False))
            return
        require_untracked(settings(Parts(package))[1])
        info = charts.get(args.chart)
        if info is None or len(info["owners"]) != 1:
            raise ValueError("choose a chart used once in the main story")
        unique_links(package, [args.chart])
        root = xml(package, args.chart)
        before = ET.tostring(root)
        changes = {}
        if args.mode in ("switch", "set"):
            from validate_docx import MAX_BOOK, require_valid
            book = info["workbook"]
            if not book or not book.lower().endswith(".xlsx"):
                raise ValueError("expected an embedded XLSX workbook")
            if package.getinfo(book).file_size > MAX_BOOK:
                raise ValueError("embedded XLSX exceeds review limit")
            data = require_valid(book, package.read(book))
            if args.mode == "switch":
                from chart_series import switch
                switch(root, data)
            else:
                from chart_edit import update_book, update_chart
                unique_links(package, [book])
                if (args.source.suffix.lower() != args.output.suffix.lower() or not args.value.is_finite()
                        or not -307 <= args.value.adjusted() <= 307 or len(args.value.as_tuple().digits) > 15):
                    raise ValueError("keep the document type and supply a finite number of at most 15 digits")
                value = str(args.value)
                sheet, count = update_chart(root, args.cell, value)
                updated = require_valid(book, update_book(data, sheet, args.cell, value))
                save(package, args.output, {args.chart: root, book: updated})
                print(json.dumps(dict(chart=args.chart, workbook=book, cell=args.cell, cache_points=count)))
                return
        else:
            edit(root, args)
            if args.monochrome:
                changes.update(monochrome(package, args.chart, root, args.monochrome))
        if ET.tostring(root) == before and not any(ET.tostring(xml(package, k)) != ET.tostring(v)
                                                  for k, v in changes.items()):
            raise ValueError("choose an option that changes the chart")
        save(package, args.output, {args.chart: root, **changes})
        print(json.dumps({"chart": args.chart, "owners": info["owners"]}))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, ArithmeticError, AttributeError, KeyError, TypeError, BadZipFile, ET.XMLSyntaxError, OSError) as exc:
        raise SystemExit(str(exc)) from None
