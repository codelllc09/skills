"""Read slide content and geometry, optionally render pages and numbered previews."""
import argparse
from collections import Counter
from io import BytesIO
from itertools import combinations
import json
import math
import re
from pathlib import Path
import shutil
import subprocess
import warnings as pywarnings
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

from lxml import etree as ET
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.exc import InvalidXmlError
from pptx.opc.constants import CONTENT_TYPE as CT
from pptx.package import Package
from pptx.util import Inches
from format_checks import (A, DGM, M, MAX_AXIS_ID, MC, P, bullet_size, connector_info, diagram_nodes,
                           partial_content, unsigned)
from package_io import RID, check_conversion, parse, save
from table_totals import flatten

C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
OBJECT_FIELDS = ("id name type text xywh style alt hidden placeholder placeholder_type "
                 "connector rows plots series categories data_issues picture_geometry").split()


def check_chart(chart):
    """Match the cache for every series (including X/Y and bubble size) to its own workbook."""
    from openpyxl import load_workbook
    from openpyxl.utils.exceptions import InvalidFileException
    from chart_data import compare, values
    from validate_pptx import workbook
    refs = list(chart.part._element.iter(C+"numRef", C+"strRef", C+"multiLvlStrRef"))
    if not refs:
        return ["no linked data ranges"]
    findings = []
    try:
        part = chart.part.chart_workbook.xlsx_part
        if part is None:
            return ["missing embedded workbook"]
        issues, _, _ = workbook(str(part.partname).lstrip("/"), part.blob)
        findings.extend(f"{entry[1]}: {entry[0]}" for entry in issues)
        with pywarnings.catch_warnings():
            pywarnings.filterwarnings("ignore", message="Workbook contains no stylesheet", module="openpyxl.*")
            book = load_workbook(BytesIO(part.blob), read_only=True, data_only=True, keep_links=False)
    except (KeyError, ValueError, OSError, BadZipFile, InvalidFileException, ET.XMLSyntaxError):
        return findings or ["external or unreadable workbook"]
    try:
        if any(not 0 <= int(n.get("val", "-1")) <= MAX_AXIS_ID
               for n in chart.part._element.iter(C+"axId", C+"crossAx")):
            findings.append("incompatible axis ID, check with compose.py --repair-axes")
        for ref in refs:
            formula = ref.findtext(C+"f") or ""
            numeric = ref.tag == C+"numRef"
            try:
                expected = values(book, formula, numeric)
                if not compare(ref.find(ref.tag.removesuffix("Ref")+"Cache"), expected, numeric):
                    findings.append("inconsistent chart cache: "+formula)
            except ValueError as exc:
                findings.append(f"{formula}: {exc}")
    finally:
        book.close()
    return findings


def alternate_chart_issues(slide):
    """The shapes API skips both branches. Check each referenced chart once."""
    seen = set()
    for group in slide.element.iter(MC+"AlternateContent"):
        for node in group.iter(C+"chart"):
            rid = node.get(RID+"id")
            if rid in seen:
                continue
            seen.add(rid)
            rel = slide.part.rels.get(rid)
            if rel is None or rel.is_external or not rel.reltype.endswith("/chart"):
                yield ["chart", rid, "missing or external chart relationship"]
                continue
            chart = getattr(rel.target_part, "chart", None)
            if chart is None:
                yield ["chart", rid, "unreadable chart part"]
                continue
            for error in check_chart(chart):
                yield ["chart", rid, error]


def supplemental_content(slide):
    """Report recoverable text separately. It is not a rendering or a formula evaluation."""
    for node in slide.element.iter(P+"sp", P+"graphicFrame"):
        # Read one branch only, including inside nested compatibility groups.
        if any(branch is not branch.getparent()[0] for branch in node.iterancestors(MC+"Choice", MC+"Fallback")):
            continue
        props = node.find("./*/"+P+"cNvPr")
        sid = props.get("id") if props is not None else None
        if next(node.iterancestors(MC+"AlternateContent"), None) is not None:
            texts = [t.text for t in node.iter(A+"t") if t.text]
            if texts:
                yield dict(shape=sid, kind="alternate content", runs=texts)
        for equation in node.iter(M+"oMath"):
            yield dict(shape=sid, kind="equation", runs=[t.text for t in equation.iter(M+"t") if t.text])
        for obj in node.iter(P+"oleObj"):
            yield dict(shape=sid, kind="embedded object", program=obj.get("progId"))
        for data in node.iter(DGM+"relIds"):
            rel = slide.part.rels.get(data.get(RID+"dm"))
            if rel is None or rel.is_external or not rel.reltype.endswith("/diagramData"):
                yield dict(shape=sid, kind="SmartArt", error="missing or external diagram data")
                continue
            try:
                model = parse(rel.target_part.blob)
                labels = [text for _, text in diagram_nodes(model)]
                yield dict(shape=sid, kind="SmartArt", labels=[v for v in labels if v])
            except (ValueError, ET.XMLSyntaxError, KeyError):
                yield dict(shape=sid, kind="SmartArt", error="unreadable diagram data")


def picture_geometry(shape):
    # A placeholder may inherit its dimensions yet have no drawable geometry.
    for _ in range(3):  # slide, layout, master
        if shape is None:
            break
        props = shape.element.find(P+"spPr")
        if props is not None and any(props.find(A+t) is not None for t in ("prstGeom", "custGeom")):
            return True
        shape = getattr(shape, "_base_placeholder", None)
    return False


def data_view(chart):
    """Read equivalent category series on a copy, keeping native 3-D markup intact."""
    root = chart.part._element
    types = {C+kind+"3DChart": C+kind+"Chart" for kind in ("area", "bar", "line", "pie")}
    if next(root.iter(*types), None) is None:
        return chart
    from copy import deepcopy
    from pptx.chart.chart import Chart
    from pptx.oxml import parse_xml
    view = deepcopy(root)
    for plot in view.iter(*types):
        plot.tag = types[plot.tag]
    return Chart(parse_xml(ET.tostring(view)), chart.part)


def chart_values(chart):
    view = data_view(chart)
    rows = []
    for series in view.series:
        item = {"name": series.name, "values": list(series.values)}
        for key in ("xVal", "bubbleSize"):
            vector = series._element.find(C+key)
            if vector is not None:
                item[key] = [p.findtext(C+"v") for p in vector.iter(C+"pt")]
        rows.append(item)
    return rows, [str(k) for k in view.plots[0].categories]


def object_style(element):
    """Local declarations only. Preserve mixed formatting without repeating the text."""
    from format_diff import body_fields, display, drawing_fields

    def compact(fields):
        result = {}
        for key, spans in sorted(fields.items()):
            if key != "text":
                result[key] = (display(spans[0][1]) if len(spans) == 1 and spans[0][0] == 0 else
                               [[pos, display(value)] for pos, value in spans])
        return result

    props = element.find(P+"grpSpPr" if element.tag == P+"grpSp" else P+"spPr")
    result = compact(drawing_fields(props))
    for cell, n, fields in body_fields(element):
        if row := compact(fields):
            if cell:
                row["cell"] = cell
            if n:
                row["paragraph"] = n
            result.setdefault("paragraphs" if n else "cells", []).append(row)
    return result


def describe(shape, check=False, *, connectors=True, keep_element=False):
    obj = {"id": shape.shape_id, "name": shape.name, "type": getattr(shape.shape_type, "name", "UNKNOWN")}
    props = shape.element.find("./*/{*}cNvPr")
    if props is not None and props.get("descr"):
        obj["alt"] = props.get("descr")
    if props is not None and props.get("hidden") in ("1", "true", "on"):
        obj["hidden"] = True
    dims = (shape.left, shape.top, shape.width, shape.height)
    if None not in dims:
        obj["xywh"] = [round(v / Inches(1), 4) for v in dims]
        if shape.element.tag == P+"cxnSp" and shape.rotation % 180 == 90:
            # Vertical elbows have an unrotated drawing frame around the same center.
            x, y, w, h = obj["xywh"]
            obj["xywh"] = [round(x+(w-h)/2, 4), round(y+(h-w)/2, 4), h, w]
    if connectors and shape.element.tag == P+"cxnSp":
        obj["connector"] = connector_info(shape.element)
    if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
        obj["children"] = [describe(item, check, connectors=connectors, keep_element=keep_element)
                           for item in shape.shapes]
    elif shape.has_table:
        obj["rows"] = [[cell.text for cell in row.cells] for row in shape.table.rows]
    elif shape.has_chart:
        chart = shape.chart
        obj["plots"] = [ET.QName(p).localname for p in chart.part._element.find(".//"+C+"plotArea")
                        if isinstance(p.tag, str) and p.tag.endswith("Chart")]
        try:
            obj["series"], obj["categories"] = chart_values(chart)
        except (AttributeError, IndexError, KeyError, NotImplementedError, TypeError, ValueError):
            # Some standard plots (e.g. stock) have no python-pptx series class.
            obj["data_issues"] = ["unsupported plot data"]
        if check:
            obj.setdefault("data_issues", []).extend(check_chart(chart))
    elif shape.has_text_frame:
        obj["text"] = shape.text
    if shape.is_placeholder:
        obj["placeholder"] = shape.placeholder_format.idx
        ph = shape.element.find("./*/"+P+"nvPr/"+P+"ph")
        if ph is not None:
            obj["placeholder_type"] = ph.get("type", "obj")
        if check and shape.element.tag == P+"pic":
            obj["picture_geometry"] = picture_geometry(shape)
    if keep_element:
        # Defer style parsing until after object selection. IDs alone can be ambiguous.
        obj["_element"] = shape.element
    return obj


def issues(objects, width, height, *, parent_hidden=False):
    boxes = []
    for obj in objects:
        for error in obj.get("data_issues", []):
            yield ["chart", obj["id"], error]
        hidden = parent_hidden or obj.get("hidden", False)
        if "children" in obj:
            # Visibility affects the layout, never the integrity of nested data.
            yield from issues(obj["children"], None, None, parent_hidden=hidden)
        picture = obj["type"] in ("PICTURE", "LINKED_PICTURE") or "picture_geometry" in obj
        if obj.get("picture_geometry") is False or (
                picture and ("xywh" not in obj or min(obj["xywh"][2:]) <= 0)):
            yield ["missing picture geometry", obj["id"]]
        if hidden:
            continue
        if re.search(r"\b(?:TODO|Lorem ipsum|XXX)\b|\[insert\b", obj.get("text", ""), re.I):
            yield ["placeholder", obj["id"]]
        if "xywh" not in obj:
            continue
        x, y, w, h = obj["xywh"]
        if width is not None and min(x, y, width-x-w, height-y-h) < -0.01:
            yield ["outside", obj["id"]]
        if picture or obj.get("text", "").strip() or "rows" in obj or "plots" in obj:
            boxes.append((obj, picture))
    for (a, back_pic), (b, front_pic) in combinations(boxes, 2):
        if back_pic and front_pic:
            continue
        x, y, w, h = a["xywh"]
        u, v, s, t = b["xywh"]
        dx = min(x+w, u+s) - max(x, u)
        dy = min(y+h, v+t) - max(y, v)
        if dx <= 0.02 or dy <= 0.02 or dx * dy <= 0.05 * min(w*h, s*t):
            continue
        # Fully contained captions on a backdrop are common. Covering them in reverse order is a risk.
        if back_pic and s-dx <= .02 and t-dy <= .02:
            continue
        yield ["picture overlap" if back_pic or front_pic else "overlap", a["id"], b["id"]]


def preview_source(source, folder, parts):
    """LibreOffice reads integer bullet sizes but ignores percentage strings."""
    changes = {}
    with ZipFile(source) as package:
        check_conversion(package)
        for name in parts:
            data = package.read(name)
            if b"buSzPct" not in data:
                continue
            root = parse(data)
            for node in root.iter(A+"buSzPct"):
                value = node.get("val", "")
                size = bullet_size(value)
                if size is not None and "%" in value:
                    node.set("val", str(size))
                    changes[name] = root
        if changes:
            if any(name.lower().startswith("_xmlsignatures/") for name in package.namelist()):
                pywarnings.warn("Signed file: verify bullet sizes in PowerPoint.")
                return source.resolve()
            path = folder / ("preview" + source.suffix)
            save(package, path, changes)
            return path
    return source.resolve()


def convert_pdf(office, source, folder, export):
    for attempt in (1, 2):
        dest = folder / str(attempt)
        dest.mkdir()
        if attempt == 2:
            # Isolate both the profile and the input. Never delete an editor's lock.
            source = Path(shutil.copyfile(source, dest / ("retry" + source.suffix)))
        try:
            result = subprocess.run([office, "-env:UserInstallation=" + (dest / "profile").as_uri(),
                                     "--headless", "--norestore", "--convert-to", export,
                                     "--outdir", str(dest), str(source)],
                                    capture_output=True, timeout=120)
        except subprocess.TimeoutExpired:
            raise SystemExit("LibreOffice conversion timed out after 120 seconds") from None
        pdf = dest / (source.stem + ".pdf")
        if result.returncode == 0 and pdf.is_file() and pdf.stat().st_size:
            return pdf
        message = (result.stderr + b"\n" + result.stdout).decode(errors="replace").lower()
        reason = "no usable PDF"
        if "source file could not be loaded" in message:
            reason = "cannot load source; check the input and Impress installation"
        elif re.search(r"\b(?:lock(?:ed|ing|file)?|temporarily unavailable|resource busy)\b", message):
            if attempt == 1:
                continue
            reason = "file or profile busy"
        raise SystemExit(f"LibreOffice conversion failed (exit {result.returncode}, attempt {attempt}): {reason}")


def native_pages(source, deck, exports, numbers, folder):
    """Use only the original, never a resaved copy or an export of an older revision."""
    from hashlib import file_digest, sha256
    from PIL import Image
    from format_checks import slide_id, slide_rows
    try:
        report = json.loads((exports/"report.json").read_text(encoding="utf-8-sig"))
        if report["application"] != "Microsoft PowerPoint" or report["preview"] is not True:
            raise ValueError
        row, = [r for r in report["results"] if r["file"] == source.name]
        with source.open("rb") as stream:
            digest = file_digest(stream, "sha256").hexdigest()
        if row["ok"] is not True or row["sourceIntact"] is not True or row["sourceSha256"].lower() != digest:
            raise ValueError
        pages = row["before"]["pages"]
        ids = [slide_id(item) for item in slide_rows(deck._element)]
        if None in ids or len(set(ids)) != len(ids) or ids != [p["id"] for p in pages]:
            raise ValueError
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        raise SystemExit("PowerPoint preview does not match this file. Export the current original again.") from None

    rendered = []
    before = exports/(source.stem+".before")
    height = round(1440 * deck.slide_height / deck.slide_width)
    for n in numbers:
        page, name = pages[n-1], f"slide-{n}.png"
        try:
            data = (before/name).read_bytes()
            if page.get("unstable") or sha256(data).hexdigest() != page["png"].lower():
                raise ValueError
            with Image.open(BytesIO(data), formats=["PNG"]) as image:
                if image.width != 1440 or abs(image.height - height) > 1 or image.is_animated:
                    raise ValueError
                image.load()
        except (OSError, ValueError, SyntaxError, KeyError, AttributeError, Image.DecompressionBombError):
            raise SystemExit(f"PowerPoint preview missing, unstable or invalid on slide {n}. Re-export it.") from None
        path = folder/name
        path.write_bytes(data)
        rendered.append(path)
    return rendered


def office_pages(source, folder, numbers, selected, parts):
    office = shutil.which("libreoffice") or shutil.which("soffice")
    if not office or not shutil.which("pdftoppm"):
        raise SystemExit("preview requires LibreOffice and pdftoppm on PATH")
    source = preview_source(source, folder, parts)
    export = "pdf"
    if selected:
        export = "pdf:impress_pdf_Export:" + json.dumps({
            "ExportHiddenSlides": {"type": "boolean", "value": "true"},
            "PageRange": {"type": "string", "value": ",".join(map(str, numbers))}})
    pdf = convert_pdf(office, source, folder, export)
    subprocess.run(["pdftoppm", "-scale-to", "1440", "-png", str(pdf), str(folder / "slide")],
                   check=True, timeout=180)
    return sorted(folder.glob("slide-*.png"), key=lambda p: int(p.stem.split("-")[-1]))


def render(source, directory, numbers, selected, parts, *, powerpoint=None, deck=None):
    from PIL import Image, ImageDraw
    if directory.exists():
        raise FileExistsError(directory)
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        rendered = (native_pages(source, deck, powerpoint, numbers, folder) if powerpoint
                    else office_pages(source, folder, numbers, selected, parts))
        if len(rendered) != len(numbers):
            raise SystemExit("page count mismatch; verify hidden slides and export settings")
        directory.mkdir(parents=True, exist_ok=False)
        pages = [directory/f"slide-{number}.png" for number in numbers]
        for path, dest in zip(rendered, pages):
            shutil.move(path, dest)
    if selected and len(numbers) == 1:
        return
    for start in range(0, len(pages), 12):
        chunk = pages[start:start+12]
        cols = min(3, len(chunk))
        sheet = Image.new("RGB", (cols*408, math.ceil(len(chunk)/cols)*266), "#e8ebee")
        draw = ImageDraw.Draw(sheet)
        for i, path in enumerate(chunk):
            x, y = i % cols * 408, i // cols * 266
            with Image.open(path) as image:
                image.thumbnail((394, 232))
                sheet.paste(image, (x+(408-image.width)//2, y+6))
            draw.text((x+8, y+240), "Slide " + str(numbers[start+i]), fill="#202933")
        sheet.save(directory / f"overview-{start//12+1}.png")


def read_deck(source):
    # Presentation() excludes templates, but the package reader supports them.
    if isinstance(source, (str, Path)) and Path(source).suffix.lower() == ".potx":
        part = Package.open(source).main_document_part
        if part.content_type != CT.PML_TEMPLATE_MAIN:
            raise ValueError("expected a PowerPoint template")
        return part.presentation
    return Presentation(source)


def object_view(objects, spec, tree):
    """Filter the report only. Keep parent groups so local coordinates retain their meaning."""
    if spec == "top":
        rows = [obj.copy() for obj in objects]
        for row in rows:
            if "children" in row:
                row["child_count"] = len(row.pop("children"))
        return rows
    wanted = {unsigned(token) for token in spec.split(",")}
    if None in wanted:
        raise ValueError("--objects expects top or comma-separated IDs, e.g. 7,12")
    # Compatibility branches can reuse an ID that appears unique in the shapes API.
    counts = Counter(unsigned(node.get("id")) for node in tree.iter(P+"cNvPr"))
    readable = {obj["id"] for obj in flatten(objects) if counts[obj["id"]] == 1}
    if missing := wanted - readable:
        raise ValueError(f"--objects missing or ambiguous IDs on this slide: {sorted(missing)}")

    def select(items):
        rows = []
        for obj in items:
            if obj["id"] in wanted:
                rows.append(obj)
            elif "children" in obj and (children := select(obj["children"])):
                rows.append(dict(obj, children=children, child_count=len(obj["children"])))
        return rows

    return select(objects)


def field_names(value):
    fields = {key.strip() for key in value.split(",")}
    if unknown := fields.difference(OBJECT_FIELDS):
        raise argparse.ArgumentTypeError(f"unknown or empty fields: {sorted(unknown)}. "
                                         f"Choose from {', '.join(OBJECT_FIELDS)}")
    return fields | {"id", "hidden", "child_count"}


def project(objects, fields, required):
    """Keep ancestor paths, source IDs and visibility even for sparse projections."""
    rows = []
    for obj in objects:
        children = project(obj["children"], fields, required) if "children" in obj else []
        if required and not children:
            value = obj.get(required)
            if value is None or (isinstance(value, str) and not value.strip()):
                continue
        row = {k: v for k, v in obj.items() if fields is None or k in fields}
        if fields and "style" in fields:
            try:
                row["style"] = object_style(obj["_element"])
            except (ValueError, OverflowError) as exc:
                raise ValueError(f"invalid style on object {obj['id']}: {exc}") from None
        if "children" in obj:
            if len(children) != len(obj["children"]):
                row.setdefault("child_count", len(obj["children"]))
            row["children"] = children
        rows.append(row)
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--preview", type=Path, help="new directory for preview images")
    parser.add_argument("--powerpoint", type=Path, metavar="DIR",
                        help="use verified original PNGs from powerpoint.ps1 for --preview")
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--slide", type=int, help="limit inspection and preview to this one-based slide")
    scope.add_argument("--slides", help="inspect, check or preview slides once in deck order, e.g. 3,8,12-14")
    parser.add_argument("--check", action="store_true", help="flag geometry, placeholders and chart data issues")
    parser.add_argument("--totals", type=Path, help="JSON list of native table totals to verify")
    parser.add_argument("--fields", type=field_names, metavar="LIST",
                        help="comma-separated object fields (ID retained): "+", ".join(OBJECT_FIELDS))
    parser.add_argument("--has", choices=("text", "alt", "rows", "plots", "connector", "placeholder"),
                        help="keep objects with this field and their parent groups. Skip blank text.")
    inspect = parser.add_mutually_exclusive_group()
    inspect.add_argument("--summary", action="store_true",
                         help="omit object details, notes and layout lists without changing the requested checks")
    inspect.add_argument("--objects", metavar="top|IDs",
                         help="with --slide, show top-level objects or selected IDs (e.g. 7,12) and all page findings")
    inspect.add_argument("--template", action="store_true", help="inspect master/layout bindings, fixed content and slots")
    inspect.add_argument("--style", action="store_true", help="sample fonts and colors without slide text or notes")
    parser.add_argument("--layout", metavar="PART", help="inspect a layout by part even without a sample slide")
    args = parser.parse_args()
    if args.powerpoint and not args.preview:
        parser.error("--powerpoint requires --preview")
    if args.objects is not None and args.slide is None:
        parser.error("--objects requires --slide N")
    projecting = args.fields is not None or args.has is not None
    if projecting and (args.summary or args.template or args.style):
        parser.error("--fields and --has require object output. Omit --summary, --template and --style.")
    if args.slides is not None and (args.template or args.style):
        parser.error("use --slide or the whole deck for template and style inspection")
    if args.layout is not None and (not args.template or args.slide is not None):
        parser.error("use --layout with --template and without --slide")
    if (args.template or args.style) and (args.check or args.preview or args.totals):
        parser.error("inspect the template or style separately from checks and previews")
    deck = read_deck(args.source)
    selected = args.slide is not None or args.slides is not None
    if selected:
        from compose import selection
        spec = str(args.slide) if args.slide is not None else args.slides
        if not spec:
            raise ValueError("empty slide selection")
        numbers = sorted(set(selection(spec, len(deck.slides))))
    else:
        numbers = range(1, len(deck.slides)+1)
    width, height = (round(v / Inches(1), 4) for v in (deck.slide_width, deck.slide_height))
    if args.template or args.style:
        from template_info import style, template
        pages = [(args.slide, deck.slides[args.slide-1])] if args.slide else list(enumerate(deck.slides, 1))
        single = args.slide is not None
        details = template(deck, pages, single, args.layout) if args.template else style(deck, pages, single)
        print(json.dumps(dict(inches=[width, height], slides=len(deck.slides), **details),
                         ensure_ascii=False, separators=(",", ":")))
        return
    structural = []
    if args.check and not selected:
        from presentation_types import audit_presentation
        structural = audit_presentation(args.source)[0]
        for part in deck.part.package.iter_parts():
            if (part.content_type.lower() != "image/jpeg" and part.partname.lower().endswith((".jpeg", ".jpg"))
                    and part.blob.startswith(b"\xff\xd8\xff")):
                structural.append((part.partname.lstrip("/"), "wrong JPEG content type", part.content_type))
    try:
        layouts = [[layout.name for layout in master.slide_layouts] for master in deck.slide_masters]
    except (AttributeError, InvalidXmlError, KeyError) as exc:
        if not structural:
            raise ValueError("invalid master or layout reference; run validate_pptx.py") from exc
        layouts = None
    compact = args.summary or args.objects is not None or projecting
    styles = args.fields is not None and "style" in args.fields
    separators = (",", ":") if compact else None
    header = dict(inches=[width, height], slides=len(deck.slides))
    header.update({"check": args.check} if compact else {"layouts": layouts})
    header["structural"] = structural
    if layouts is None:
        print(json.dumps(header, separators=separators))
        raise SystemExit(1)
    if args.totals:
        from table_totals import load_rules, table_issues
        rules = load_rules(args.totals, numbers)
    if args.preview:
        header["preview_source"] = "PowerPoint" if args.powerpoint else "LibreOffice"
        if compact:
            header["preview_dir"] = str(args.preview)
    print(json.dumps(header, ensure_ascii=False, separators=separators))
    visible = []
    preview_parts = set()
    warnings = bool(structural)
    wrong_sum = False
    for i in numbers:
        slide = deck.slides[i-1]
        hidden = slide.element.get("show", "1") in ("0", "false", "off")
        if selected or not hidden:
            visible.append(i)
            if args.preview and not args.powerpoint:
                layout = slide.slide_layout
                preview_parts.update(p.part.partname.lstrip("/") for p in (slide, layout, layout.slide_master))
        tree = slide.element.find(P+"cSld/"+P+"spTree")
        objects = [describe(shape, args.check, keep_element=styles) for shape in slide.shapes]
        flags = list(issues(objects, width, height))
        if args.check:
            from line_checks import crossings
            flags.extend(alternate_chart_issues(slide))
            outside = {f[1] for f in flags if f[0] == "outside"}
            for finding in crossings(tree, (deck.slide_width, deck.slide_height)):
                if finding[0] != "outside" or finding[1] not in outside:
                    flags.append(finding)
        if args.check and selected:
            from format_checks import chart_issues, slide_issues
            flags.extend(slide_issues(slide.element))
            for rel in slide.part.rels.values():
                if not rel.is_external and rel.reltype.endswith("/chart"):
                    flags.extend(chart_issues(rel.target_part._element))
        if args.totals:
            errors = list(table_issues(rules, i, objects))
            wrong_sum |= bool(errors)
            flags.extend(errors)
        warnings |= bool(flags)
        # Resolve notes even when not printing them: duplicate relationships must still fail.
        notes = slide.notes_slide.notes_text_frame if slide.has_notes_slide else None
        note_text = notes.text if notes is not None else ""
        partial = list(partial_content(slide.element))
        if args.preview and not args.powerpoint and (selected or not hidden):
            for item in partial:
                if item["kind"] == "equation":
                    item["preview"] = "Verify in PowerPoint. The preview may show fallback text or resize the equation."
        page = dict(slide=i, hidden=hidden, layout=slide.slide_layout.name,
                    partial=partial, supplement=list(supplemental_content(slide)) if partial else [])
        if compact:
            page["object_count"] = sum(1 for _ in flatten(objects))
            if not args.summary:
                view = object_view(objects, args.objects, tree) if args.objects is not None else objects
                page["objects"] = project(view, args.fields, args.has) if projecting else view
        else:
            page.update(notes=note_text, objects=objects)
        page["review"] = flags
        print(json.dumps(page, ensure_ascii=False, separators=separators))
    if args.preview:
        render(args.source, args.preview, visible, selected, preview_parts, powerpoint=args.powerpoint, deck=deck)
    if wrong_sum or (args.check and warnings):
        raise SystemExit(1)


if __name__ == "__main__":
    try:
        main()
    except (BadZipFile, KeyError, OSError, ValueError, ET.XMLSyntaxError, subprocess.SubprocessError) as exc:
        raise SystemExit(str(exc)) from None
