"""Locate table, media and chart changes without returning labels, values or links."""
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from io import BytesIO
import re
from zipfile import BadZipFile, ZipFile

from lxml import etree as ET

from format_checks import A, C, P, LABEL_CONTENT, label_content, label_switches, unsigned
from format_diff import SHAPES, record
from package_io import RID, parse
from table_totals import flatten

X = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


def object_id(element):
    parent = next(element.iterancestors(*SHAPES), None)
    node = parent.find("./*/"+P+"cNvPr") if parent is not None else None
    return unsigned(node.get("id")) if node is not None else None


def image_stamp(images, layer, part, blip, primary):
    owner = layer, object_id(blip)
    # A vector original and its raster fallback are independently editable.
    stamps = [sha256(primary.blob).digest()]
    rel = part.rels.get(blip.get(RID+"embed"))
    if (rel is not None and not rel.is_external and rel.reltype.endswith("/image")
            and rel.target_part != primary):
        stamps.append(sha256(rel.target_part.blob).digest())
    images.setdefault(owner, []).append(stamps)


def related_stamp(rel, cache):
    """Compare an internal target by bytes, never by its package path or local rId."""
    if rel is None:
        return None
    if rel.is_external:
        return rel.reltype, "external", rel.target_ref
    part = rel.target_part
    if part not in cache:
        cache[part] = part.content_type, sha256(part.blob).digest()
    return rel.reltype, "internal", cache[part]


def series_rows(root):
    area = root.find(".//"+C+"plotArea")
    plots = (g for g in area if g.find(C+"ser") is not None)
    for plot, group in enumerate(plots, 1):
        for series, row in enumerate(group.findall(C+"ser"), 1):
            yield plot, series, group, row


def points(root, shape):
    result = {}
    for plot, series, _, row in series_rows(root):
        for field in ("cat", "val", "xVal", "yVal", "bubbleSize"):
            for pt in row.iterfind(C+field+"//"+C+"pt"):
                index = unsigned(pt.get("idx"))
                if index is None:
                    continue
                value = pt.findtext(C+"v", "")
                if pt.getparent().tag in (C+"numCache", C+"numLit"):
                    try:
                        number = Decimal(value)
                        if number.is_finite():
                            value = number
                    except InvalidOperation:
                        pass
                result.setdefault((shape, plot, series, field, index+1), []).append(value)
    return result


def label_settings(node):
    result = label_switches(node)
    for item in node:
        if item.tag == C+"numFmt":
            result["numFmt"] = item.get("formatCode"), item.get("sourceLinked")
        elif item.tag == C+"dLblPos":
            result["position"] = item.get("val")
        elif item.tag == C+"separator":
            result["separator"] = item.text
        elif item.tag == C+"tx":
            result["text"] = "".join(n.text or "" for n in item.iter(A+"t", C+"v"))
    return result


def label_block(owner, key, declared):
    block = owner.find(C+"dLbls")
    if block is None:
        return {}
    rows = {None: label_settings(block)}
    for point in block.findall(C+"dLbl"):
        idx = point.find(C+"idx")
        index = unsigned(idx.get("val")) if idx is not None else None
        if index is not None:
            rows[index+1] = label_settings(point)
    for index, fields in rows.items():
        for field, value in (fields or {"block": True}).items():
            declared[(*key, index, field)] = value
    return rows


def active_label(group, settings, *, point=False):
    """Explicit points have their own content flags. Formatting can be inherited."""
    enabled = label_content(settings)
    result = {k: v for k, v in settings.items() if k not in ("delete", "showLeaderLines")}
    for key in LABEL_CONTENT:
        result[key] = key in enabled
    if not enabled and "text" not in result:
        result.pop("position", None)
        return result
    if not point and group.tag == C+"barChart" and group.find(C+'grouping[@val="clustered"]') is not None:
        result.setdefault("position", "outEnd")
    # Desktop strips this switch on automatically placed labels in these plots.
    if settings.get("showLeaderLines") and (group.tag not in (C+"barChart", C+"lineChart", C+"radarChart")
            or group.find(".//"+C+"manualLayout") is not None or group.find(".//"+C+"leaderLines") is not None):
        result["showLeaderLines"] = True
    return result


def labels(root, shape):
    """Keep the declared scope for raw comparison, including fully shadowed settings."""
    result, declared, common = {}, {}, {}
    for plot, series, group, row in series_rows(root):
        if series == 1:
            common = label_block(group, (shape, plot, None), declared)
            if common and not label_content(common[None]) and not any("text" in v for v in common.values()):
                common = {}
        # A series block replaces the whole plot block, including its points.
        block = label_block(row, (shape, plot, series), declared) or common
        if not block:
            continue
        defaults = active_label(group, block[None])
        for index, fields in block.items():
            inherited = {} if index is None else defaults
            values = defaults if index is None else active_label(group, fields, point=True)
            for field, value in values.items():
                if inherited.get(field, False) != value:
                    result[shape, plot, series, index, field] = value
    return result, declared


def stamp(node):
    return node.tag, sorted(node.items()), node.text, [stamp(c) for c in node]


def cells(data, strings):
    result = {}
    for node in parse(data).iterfind(X+"sheetData/"+X+"row/"+X+"c"):
        ref = node.get("r", "")
        if re.fullmatch("[A-Z]{1,3}[1-9][0-9]{0,6}", ref):
            index = unsigned(node.findtext(X+"v")) if node.get("t") == "s" else None
            text = strings[index] if index is not None and index < len(strings) else None
            result.setdefault(ref, []).append((stamp(node), text))
    return result


def changed(left, right):
    for key, item in left.items():
        if key not in right or item != right[key]:
            yield key
    for key in right:
        if key not in left:
            yield key


def table_grid(shape):
    """A merge can conceal unchanged text. Track both spans and covered cells."""
    table, sid = shape.table, shape.shape_id
    for col, column in enumerate(table.columns, 1):
        yield (sid, "width", None, col), column.width
    for row, line in enumerate(table.rows, 1):
        yield (sid, "height", row, None), line.height
        for col, cell in enumerate(line.cells, 1):
            merge = (cell.span_height, cell.span_width, cell._tc.hMerge, cell._tc.vMerge)
            if merge != (1, 1, False, False):
                yield (sid, "merge", row, col), merge


def table_text(objects):
    return {(obj["id"], "text", r, c): text for obj in flatten(objects)
            for r, row in enumerate(obj.get("rows", ()), 1) for c, text in enumerate(row, 1)}


def string_table(data, raw_formats):
    if not data:
        return []
    root = parse(data)
    if not raw_formats:
        # Excel drops xml:space on the empty chart corner. Whitespace,
        # including leading and trailing spaces on real labels, matters.
        for node in root.iter(X+"t"):
            if not node.text and not len(node):
                node.attrib.pop("{http://www.w3.org/XML/1998/namespace}space", None)
    return [stamp(item) for item in root.findall(X+"si")]


def book_changes(a, b, *, raw_formats=False):
    """Open changed books only. Equal member bytes still leave a container change."""
    try:
        with ZipFile(BytesIO(a)) as left, ZipFile(BytesIO(b)) as right:
            names = []
            for book in (left, right):
                parts = [i.filename for i in book.infolist() if not i.is_dir()]
                names.append(set(parts))
                if len(names[-1]) != len(parts):
                    yield dict(reason="duplicate parts")
                    return
            sst = "xl/sharedStrings.xml"
            strings = [book.read(sst) if sst in ns else None for book, ns in zip((left, right), names)]
            changed_strings = strings[0] != strings[1]
            tables = [string_table(data, raw_formats) if changed_strings else [] for data in strings]
            found = False
            for name in sorted(names[0] | names[1]):
                x = left.read(name) if name in names[0] else None
                y = right.read(name) if name in names[1] else None
                if x and y and (x != y or changed_strings) and re.fullmatch(r"xl/worksheets/sheet[0-9]+\.xml", name):
                    specific = False
                    for address in changed(cells(x, tables[0]), cells(y, tables[1])):
                        specific = found = True
                        yield dict(part=name, cell=address)
                    if specific:
                        continue
                if x == y:
                    continue
                found = True
                public = re.fullmatch(r"xl/(?:worksheets/sheet\d+|tables/table\d+|workbook|styles|sharedStrings)\.xml", name)
                yield dict(part=name if public else "other", reason="added" if x is None else
                           "removed" if y is None else "changed")
            if not found:
                yield dict(reason="repacked")
    except (BadZipFile, KeyError, OSError, ValueError, RuntimeError, ET.LxmlError):
        yield dict(reason="unreadable")


def node_changes(before, after, key):
    # Only give a position when both models agree on the ordered, unique node IDs.
    left, right = (page["_diagram_nodes"].get(key, []) for page in (before, after))
    if len(left) != 1 or len(right) != 1:
        return []
    ids = [i for i, _ in left[0]]
    if not all(ids) or len(set(ids)) != len(ids) or ids != [i for i, _ in right[0]]:
        return []
    return [i for i, (a, b) in enumerate(zip(left[0], right[0]), 1) if a != b]


def locate(report, slide, before, after, *, raw_formats=False):
    def add(**what):
        record(report, "locations", slide, what)

    def table_changes(a, b):
        for shape, field, row, col in changed(a, b):
            coords = {k: v for k, v in (("row", row), ("column", col)) if v is not None}
            add(kind="table", shape=shape, field=field, **coords)

    table_changes(before["table_grid"], after["table_grid"])
    for layer, shape, kind, field in changed(before["object_parts"], after["object_parts"]):
        nodes = node_changes(before, after, (layer, shape)) if field == "data" else []
        if nodes:
            for i in nodes:
                add(layer=layer, shape=shape, kind=kind, field=field, node=i)
        else:
            add(layer=layer, shape=shape, kind=kind, field=field)
    if before["objects"] != after["objects"]:
        table_changes(table_text(before["objects"]), table_text(after["objects"]))
    for owner in changed(before["images"], after["images"]):
        a, b = (page["images"].get(owner, []) for page in (before, after))
        for i in range(max(len(a), len(b))):
            if i >= min(len(a), len(b)) or a[i] != b[i]:
                add(kind="image", layer=owner[0], shape=owner[1], index=i+1)
    for shape, plot, series, field, point in changed(before["_points"], after["_points"]):
        add(kind="cache", shape=shape, plot=plot, series=series, field=field, point=point)
    for shape, plot, series, point, field in changed(before["chart_labels"], after["chart_labels"]):
        add(kind="label", shape=shape, plot=plot, series=series, field=field, point=point)
    for shape in changed(before["workbooks"], after["workbooks"]):
        left, right = (page["_books"].get(shape) for page in (before, after))
        if left is None or right is None or left == right:
            add(kind="workbook", shape=shape, reason="binding")
        else:
            for item in book_changes(left, right, raw_formats=raw_formats):
                add(kind="workbook", shape=shape, **item)
