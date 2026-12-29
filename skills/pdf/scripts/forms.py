"""Cross-check AcroForm field identities with actual page annotations."""
from dataclasses import dataclass, field as member
import logging
import math
import re
from placement import bounds, frame_layout, visible


REVIEW_PT = 7


def review_size(size, location):
    if size is None:
        return
    if not math.isfinite(size) or size <= 0:
        raise ValueError(f"{location}: expected a positive font size")
    if size < REVIEW_PT:
        logging.warning("%s uses %g pt text (below %d pt). Check legibility at the intended size.",
                        location, size, REVIEW_PT)


def get(obj, name, default=None):
    from pypdf.generic import NullObject
    item = obj.get(name) if obj is not None else None
    value = item.get_object() if item is not None else None
    return default if value is None or isinstance(value, NullObject) else value


def dictionaries(refs):
    from pypdf.generic import NullObject
    for ref in refs:
        item = ref.get_object()
        if item is None or isinstance(item, NullObject):
            continue
        if not isinstance(item, dict):
            raise ValueError("invalid field or annotation")
        yield item


def identity(obj):
    ref = getattr(obj, "indirect_reference", None)
    return (ref.idnum, ref.generation) if ref else (None, id(obj))


def inherited(obj, key, default=None):
    seen = set()
    while obj is not None:
        marker = identity(obj)
        if marker in seen or len(seen) >= 64:
            raise ValueError("cyclic or deeply nested form")
        seen.add(marker)
        if key in obj:
            return get(obj, key)
        obj = get(obj, "/Parent")
    return default


def widgets(doc, selected=None):
    numbers = range(1, len(doc.pages)+1) if selected is None else sorted(selected)
    for n in numbers:
        page = doc.pages[n-1]
        for widget in dictionaries(get(page, "/Annots", [])):
            if widget.get("/Subtype") == "/Widget":
                yield n, page, widget


def has_form(doc):
    form = get(doc.root_object, "/AcroForm", {})
    return bool(next(dictionaries(get(form, "/Fields", [])), None) is not None
                or get(form, "/XFA") is not None or next(widgets(doc), None))


def signature_markers(doc, records=()):
    """Report signature indicators without disclosing values or claiming validity."""
    form = get(doc.root_object, "/AcroForm", {})
    permissions = get(doc.root_object, "/Perms", {})
    markers = {k[1:] for k in ("/DocMDP", "/UR", "/UR3") if k in permissions}
    if int(get(form, "/SigFlags", 0)) & 3:  # SignaturesExist or AppendOnly (ISO 32000-1, table 219)
        markers.add("SigFlags")
    for record in records:
        if record.kind == "/Sig":
            markers.add("empty_field" if inherited(record.raw, "/V") is None else "signature_value")
    return sorted(markers)


def visibility_issue(page, widget):
    if int(get(widget, "/F", 0)) & (1 | 2 | 32):
        return "hidden widget"
    left, bottom, right, top = visible(page)
    x, y, r, t = bounds(widget["/Rect"])
    if not (left <= x < r <= right and bottom <= y < t <= top):
        return "widget outside visible page"
    return None


def print_enabled(widget):
    return bool(int(get(widget, "/F", 0)) & 4)  # Annotation Print flag, ISO 32000-1 table 165.


def appearance_placement(widget, normal):
    """Map the transformed appearance bounds to /Rect (ISO 32000-1, 12.5.5)."""
    matrix = get(normal, "/Matrix", (1, 0, 0, 1, 0, 0))
    if not isinstance(matrix, (list, tuple)) or len(matrix) != 6:
        raise ValueError("invalid appearance matrix")
    a, b, c, d, e, f = map(float, matrix)
    det = a*d - b*c
    if not det or not all(map(math.isfinite, (det, e, f))):
        raise ValueError("invalid appearance matrix")
    u, v, p, q = bounds(normal["/BBox"])
    if u == p or v == q:
        raise ValueError("invalid appearance rectangle")
    corners = [(a*x+c*y+e, b*x+d*y+f) for x in (u, p) for y in (v, q)]
    xs, ys = zip(*corners)
    width, height = max(xs)-min(xs), max(ys)-min(ys)
    if not width or not height or not all(map(math.isfinite, (width, height))):
        raise ValueError("invalid appearance matrix")
    left, bottom, right, top = bounds(widget["/Rect"])
    sx, sy = (right-left)/width, (top-bottom)/height
    # The form XObject applies its own /Matrix when painted.
    return sx, 0, 0, sy, left-sx*min(xs), bottom-sy*min(ys)


def states(widget):
    normal = get(get(widget, "/AP", {}), "/N")
    if isinstance(normal, dict) and not hasattr(normal, "get_data"):
        return [str(v) for v in normal if v != "/Off"]
    return []


@dataclass
class Field:
    raw: dict
    linked: bool
    widgets: list = member(default_factory=list)
    issues: list = member(default_factory=list)

    @property
    def kind(self):
        return inherited(self.raw, "/FT")

    @property
    def flags(self):
        return int(inherited(self.raw, "/Ff", 0))

    @property
    def listbox(self):
        return self.kind == "/Ch" and not self.flags & 131072

    @property
    def labels(self):
        result = {}
        if self.kind == "/Ch":
            for ref in inherited(self.raw, "/Opt", []):
                item = ref.get_object()
                if isinstance(item, list):
                    if len(item) != 2:
                        raise ValueError("invalid choice entry")
                    export, label = (str(i.get_object()) for i in item)
                else:
                    export = label = str(item)
                if export in result:
                    raise ValueError("ambiguous choice export value")
                result[export] = label
        return result

    @property
    def recoverable(self):
        return (not self.linked and not self.issues and len(self.widgets) == 1
                and self.kind in ("/Ch", "/Tx", "/Btn") and "/T" in self.raw
                and "/Parent" not in self.raw and "/Kids" not in self.raw
                and self.raw.indirect_reference is not None)

    def describe(self):
        boxes = [dict(page=n, rect=list(map(float, obj["/Rect"])), options=states(obj),
                      print_enabled=print_enabled(obj))
                 for n, obj in self.widgets]
        labels = self.labels
        options = list(labels)
        if self.kind == "/Btn":
            options = list(dict.fromkeys(k for box in boxes for k in box["options"]))
            if not self.flags & 16384:
                options.append("/Off")
        info = dict(type=self.kind, readonly=bool(self.flags & 1), max_length=inherited(self.raw, "/MaxLen"),
                    linked=self.linked, recoverable=self.recoverable, options=options, labels=labels,
                    pages=sorted({n for n, _ in self.widgets}), widgets=boxes, issues=self.issues)
        if self.kind == "/Ch":
            info["listbox"] = self.listbox
            info["multi_select"] = self.listbox and bool(self.flags & 2097152)
        if self.kind == "/Tx":
            info["multiline"] = bool(self.flags & 4096)
        return info


def index(doc, *, selected=None):
    fields, by_widget, seen = {}, {}, set()

    def register(name, raw, linked):
        if not name:
            name = f"<unnamed {len(fields)+1}>"
        if name in fields:
            fields[name].issues.append("ambiguous field name")
            return fields[name]
        record = fields[name] = Field(raw, linked)
        if not get(raw, "/T"):
            record.issues.append("missing field name")
        return record

    def visit(obj, prefix="", depth=0):
        key = identity(obj)
        if key in seen or depth >= 64:
            raise ValueError("ambiguous or cyclic field tree")
        seen.add(key)
        name = ".".join(s for s in [prefix, str(get(obj, "/T", ""))] if s)
        children = list(dictionaries(get(obj, "/Kids", [])))
        inner = [kid for kid in children if kid.get("/Subtype") != "/Widget" or "/T" in kid]
        if inner:
            if len(children) != len(inner):
                raise ValueError("mixed widget and field children")
            for child in inner:
                visit(child, name, depth+1)
            return
        entry = register(name, obj, True)
        for w in children or ([obj] if obj.get("/Subtype") == "/Widget" else []):
            if identity(w) in by_widget:
                entry.issues.append("ambiguous widget owner")
            if w is not obj and identity(get(w, "/Parent")) != key:
                entry.issues.append("widget parent mismatch")
            by_widget[identity(w)] = entry

    form = get(doc.root_object, "/AcroForm", {})
    roots = get(form, "/Fields", [])
    annotations = widgets(doc, selected)
    if selected is not None:
        # Only for reading back flat widgets after a full input identity check.
        # Filtering indirect references first avoids parsing other pages' options.
        annotations = list(annotations)
        local = {identity(w) for _, _, w in annotations}
        roots = [ref for ref in roots if identity(ref) in local]
    for root in dictionaries(roots):
        visit(root)
    attached = set()
    for n, page, widget in annotations:
        key = identity(widget)
        row = by_widget.get(key)
        if row is None:
            row = register(str(get(widget, "/T", "")), widget, False)
            if "/Parent" in widget:
                row.issues.append("unlinked widget with a parent")
        if key in attached:
            row.issues.append("ambiguous widget page")
        attached.add(key)
        if "/P" in widget and identity(get(widget, "/P")) != identity(page):
            row.issues.append("widget page mismatch")
        if "/AA" in widget or "/AA" in row.raw:
            row.issues.append("field uses actions")
        row.widgets.append((n, widget))
    for key in by_widget.keys()-attached:
        by_widget[key].issues.append("widget absent from page annotations")
    return fields


def reconnect(writer, fields, selected):
    from pypdf.generic import ArrayObject, DictionaryObject, NameObject as Key
    orphans = [row for name, row in fields.items() if name in selected and row.recoverable]
    if not orphans:
        return
    root = writer.root_object
    if get(root, "/AcroForm") is None:
        root[Key("/AcroForm")] = writer._add_object(DictionaryObject())
    form = root["/AcroForm"]
    if get(form, "/Fields") is None:
        form[Key("/Fields")] = ArrayObject()
    for row in orphans:
        form["/Fields"].append(row.raw.indirect_reference)


def snapshot(record):
    return (inherited(record.raw, "/V"), get(record.raw, "/I"), get(record.raw, "/TI"),
            tuple((n, widget.get("/AS")) for n, widget in record.widgets))


def ensure_field_version(writer, records):
    """Honor the version of indexed choices and comb fields (ISO 32000-1 tables 228–231)."""
    minimum = ""
    for field in records:
        if field.kind == "/Tx" and field.flags & 16777216:
            minimum = "1.5"
            break
        if field.kind == "/Ch" and (field.flags & 2097152 or "/I" in field.raw):
            minimum = "1.4"
    catalog = str(get(writer.root_object, "/Version", "")).removeprefix("/")
    if max(writer.pdf_header.removeprefix("%PDF-"), catalog) < minimum:
        writer.pdf_header = "%PDF-"+minimum


def shared_appearances(fields, ordinary):
    """The native writer replaces /AP /N by object number, even if shared."""
    refs = {}
    if ordinary:
        for name, record in fields.items():
            for i, (_, widget) in enumerate(record.widgets):
                normal = get(widget, "/AP", {}).get("/N")
                if normal is not None:
                    refs.setdefault(identity(normal), []).append((name, i))
    return [(k, i) for group in refs.values() if len(group) > 1 for k, i in group if k in ordinary]


def widget_angle(widget):
    angle = float(get(get(widget, "/MK", {}), "/R", 0)) % 360
    if angle % 90:
        raise ValueError("widget rotation must be a multiple of 90")
    return int(angle)


def widget_layout(widget):
    left, bottom, right, top = bounds(widget["/Rect"])
    return frame_layout((0, 0, right-left, top-bottom), widget_angle(widget))


def orient_appearance(widget, normal):
    """Newly typeset content no longer includes the old stream's internal transforms."""
    from pypdf.generic import ArrayObject, FloatObject, NameObject
    _, _, matrix = widget_layout(widget)
    if matrix == (1, 0, 0, 1, 0, 0):
        normal.pop("/Matrix", None)
    else:
        normal[NameObject("/Matrix")] = ArrayObject(map(FloatObject, matrix))


def write_native(writer, fields, values, final):
    """Let the viewer rotate the page. Only the widget rotates its own text."""
    from copy import copy
    from pypdf.generic import ArrayObject, NameObject
    groups = {}
    for name in values:
        for number, widget in fields[name].widgets:
            groups.setdefault((number, widget_angle(widget)), []).append((name, widget))
    for (number, angle), group in groups.items():
        # The temporary page shares the actual widgets, never the page's rotation.
        page = copy(writer.pages[number-1])
        page.rotation = angle
        page[NameObject("/Annots")] = ArrayObject(w for _, w in group)
        updates = {name: values[name] for name, _ in group}
        writer.update_page_form_field_values(page, updates, auto_regenerate=False if final else None)
        for _, widget in group:
            normal = get(get(widget, "/AP", {}), "/N")
            if hasattr(normal, "get_data"):
                orient_appearance(widget, normal)


def text_style(form, widget):
    style = str(inherited(widget, "/DA", get(form, "/DA", "")))
    return style, re.search(r"(/\S+)\s+(\d+(?:\.\d*)?|\.\d+)\s+Tf\b", style)


def fit_line(doc, record, value):
    """Yield only the single-line widgets that need a smaller fixed size."""
    if not value or record.kind != "/Tx" or record.flags & (4096 | 8192 | 1048576 | 33554432):
        return
    if any(ord(c) < 32 for c in value):
        raise ValueError("expected single-line text")
    form = get(doc.root_object, "/AcroForm", {})
    for i, (_, widget) in enumerate(record.widgets):
        style, match = text_style(form, widget)
        if not match:
            continue
        # Leave normal autosizing alone. For narrow fields the native renderer
        # can stop shrinking before the entire value fits.
        size = float(match[2]) or REVIEW_PT
        width, height, _ = widget_layout(widget)
        border = max(1, float(get(get(widget, "/BS", {}), "/W", 1)))
        room = width - 4*border
        resources = inherited(widget, "/DR", get(form, "/DR", {}))
        resource = get(get(resources, "/Font", {}), match[1], {})
        base = str(resource.get("/BaseFont", match[1])).lstrip("/")
        widths = get(resource, "/Widths", [])
        if widths and value.isascii():
            first = int(get(resource, "/FirstChar", 0))
            codes = [ord(c)-first for c in value]
            if not all(0 <= code < len(widths) for code in codes):
                continue
            length = sum(float(widths[code].get_object()) for code in codes)/1000
        elif not widths and base.startswith(("Helvetica", "Courier", "Times-")):
            # Short ASCII entries in these standard fonts need no typesetter.
            if value.isascii() and len(value)*size*1.1 <= room and size*1.2 <= height-2*border:
                continue
            from reportlab.pdfbase import pdfmetrics
            if base not in pdfmetrics.standardFonts:
                continue
            length = pdfmetrics.stringWidth(value, base, 1)
        else:
            continue
        if length <= 0:
            raise ValueError("cannot measure entry")
        limit = min(room / length, (height-2*border) / 1.2)
        if limit < size:
            fitted = math.floor(limit*10)/10
            if fitted <= 0:
                raise ValueError("entry would overflow the field")
            yield i, style[:match.start(2)] + str(fitted) + style[match.end(2):]


def readback_pages(original, changes):
    """Shared widgets and parent fields can affect pages outside a local edit."""
    touched = {n for name in changes for n, _ in original[name].widgets}
    for record in original.values():
        for n, widget in record.widgets:
            if n in touched and ("/Parent" in widget or "/Kids" in widget or not record.linked):
                return None
    return touched


def verify_list_rows(page, normal, name, labels, top, selected):
    """Check visible labels and filled row backgrounds in a horizontal list appearance."""
    left, bottom, right, upper = bounds(normal["/BBox"])
    rows, fills, path = {}, [], []

    def operand(op, args, cm, tm):
        if op == b"re" and not cm[1] and not cm[2]:
            x, y, w, h = map(float, args)
            lo, hi = sorted((cm[3]*y+cm[5], cm[3]*(y+h)+cm[5]))
            x0, x1 = sorted((cm[0]*x+cm[4], cm[0]*(x+w)+cm[4]))
            # Ignore the full background and the widget border.
            if min(right, x1)-max(left, x0) >= (right-left)/2 and hi-lo < upper-bottom-2:
                path.append((lo, hi))
        elif op in (b"f", b"F", b"f*", b"B", b"B*", b"b", b"b*"):
            fills.extend(path)
            path.clear()
        elif op in (b"S", b"s", b"n"):
            path.clear()

    def text(chunk, cm, tm, font, size):
        x = cm[0]*tm[4]+cm[2]*tm[5]+cm[4]
        y = round(cm[1]*tm[4]+cm[3]*tm[5]+cm[5], 3)
        if chunk and left <= x < right and bottom < y < upper:
            rows[y] = rows.get(y, "")+chunk

    page.extract_xform_text(normal, visitor_operand_before=operand, visitor_text=text)
    # Blank placeholders occupy slots but do not emit a text operator.
    printed = (i for i in range(top, len(labels)) if labels[i].strip())
    marked, visible_rows = set(), set()
    for y in sorted(rows, reverse=True):
        if not rows[y].strip():
            continue
        i = next(printed, None)
        if i is None or rows[y].split() != labels[i].split():
            raise ValueError("cannot verify list text: "+name)
        visible_rows.add(i)
        if any(lo < y < hi for lo, hi in fills):
            marked.add(i)
    if not selected.issubset(visible_rows):
        raise ValueError("not all selections visible: "+name)
    if marked != selected:
        raise ValueError("cannot verify list highlight: "+name)


def verify_choice(doc, name, record, value, final):
    labels = record.labels
    multi = isinstance(value, list)
    choices = list(value) if multi else [value]
    if value is None or (value == "" and "" not in labels):
        choices = []
    if (not all(isinstance(v, str) for v in choices) or len(set(choices)) != len(choices)
            or multi and not (record.listbox and record.flags & 2097152)):
        raise ValueError("invalid saved choice: "+name)
    selected = set(choices)
    if (record.listbox or not record.flags & 262144) and not selected.issubset(labels):
        raise ValueError("unknown saved choice: "+name)
    indices = [i for i, key in enumerate(labels) if key in selected]
    saved = get(record.raw, "/I")
    if (multi or saved is not None) and saved != indices:
        raise ValueError("choice index mismatch: "+name)
    if not record.listbox:
        return
    if any(not labels[key].strip() for key in selected):
        raise ValueError("selected list entry has no visible label: "+name)
    top = get(record.raw, "/TI", 0)
    if not isinstance(top, int) or not 0 <= top < max(len(labels), 1):
        raise ValueError("invalid list offset: "+name)
    if not final:
        if indices and indices[0] < top:
            logging.warning("%s: scroll to review all selections before printing", name)
        return
    for number, widget in record.widgets:
        normal = get(get(widget, "/AP", {}), "/N")
        if hasattr(normal, "get_data"):
            verify_list_rows(doc.pages[number-1], normal, name, list(labels.values()), top, set(indices))


def verify_comb_text(page, widget, normal, value, name):
    """Extraction can insert spaces between separately drawn cells."""
    length = int(inherited(widget, "/MaxLen", 0))
    align = int(inherited(widget, "/Q", 0))
    if length <= 0 or length < len(value) or align not in (0, 1, 2):
        raise ValueError("invalid comb length or alignment: "+name)
    left, _, right, _ = bounds(normal["/BBox"])
    chunks = []

    def collect(text, cm, tm, font, size):
        if text.strip():
            x = cm[0]*tm[4]+cm[2]*tm[5]+cm[4]
            chunks.append((x, text.strip()))

    shown = page.extract_xform_text(normal, visitor_text=collect)
    if "".join(shown.split()) != "".join(value.split()):
        raise ValueError("cannot verify appearance text: "+name)
    # A single run can establish the characters, but only separate origins
    # let us distinguish an empty middle cell from an empty trailing cell.
    if right > left and all(len(text) == 1 for _, text in chunks):
        offset = (length-len(value))*align//2
        expected = [(i, ch) for i, ch in enumerate(value, offset) if not ch.isspace()]
        actual = [(math.floor((x-left)*length/(right-left)), ch) for x, ch in chunks]
        if actual != expected:
            raise ValueError("cannot verify comb position: "+name)


def verify_note(page, normal, value, name):
    """Text extraction includes lines clipped by the appearance bounding box."""
    left, bottom, right, top = bounds(normal["/BBox"])
    custom_spacing = False

    def operand(op, args, cm, tm):
        nonlocal custom_spacing
        if op in (b"Tz", b"Tc", b"Tw", b"TJ"):
            custom_spacing = True

    def line(text, cm, tm, font, size):
        text = text.rstrip()
        if not text:
            return
        x = cm[0]*tm[4]+cm[2]*tm[5]+cm[4]
        y = cm[1]*tm[4]+cm[3]*tm[5]+cm[5]
        if not (left <= x <= right and bottom <= y <= top):
            raise ValueError("multiline text outside appearance: "+name)
        if custom_spacing or not font or not text.isascii() or "\n" in text or "/Widths" in font:
            return
        from reportlab.pdfbase import pdfmetrics
        base = str(font.get("/BaseFont", "")).lstrip("/")
        if base in pdfmetrics.standardFonts:
            length = pdfmetrics.stringWidth(text, base, size)
            end_x = x+length*(cm[0]*tm[0]+cm[2]*tm[1])
            end_y = y+length*(cm[1]*tm[0]+cm[3]*tm[1])
            if not (left-0.1 <= end_x <= right+0.1 and bottom-0.1 <= end_y <= top+0.1):
                raise ValueError("multiline text outside appearance: "+name)

    shown = page.extract_xform_text(normal, visitor_operand_before=operand, visitor_text=line)
    if "".join(shown.split()) != "".join(value.split()):
        raise ValueError("cannot verify appearance text: "+name)


def verify_saved_text(doc, fields):
    """A viewer can regenerate the right value while the saved stream prints an old one."""
    for name, record in fields.items():
        value = inherited(record.raw, "/V")
        if value is None:
            value = ""  # Clearing a field may remove /V but leave its old appearance.
        if not isinstance(value, str):
            continue
        if record.kind == "/Ch" and not record.listbox:
            label = record.labels.get(value, value)
        elif record.kind == "/Tx" and not record.flags & (8192 | 1048576 | 33554432):
            label = value
        else:
            continue
        for number, widget in record.widgets:
            normal = get(get(widget, "/AP", {}), "/N")
            if not hasattr(normal, "get_data"):
                continue  # Populated fields already require a stream. A blank one can omit it.
            if record.kind == "/Tx" and record.flags & 16777216:
                verify_comb_text(doc.pages[number-1], widget, normal, label, name)
                continue
            if record.kind == "/Tx" and record.flags & 4096:
                verify_note(doc.pages[number-1], normal, label, name)
                continue
            shown = doc.pages[number-1].extract_xform_text(normal, orientations=(0, 90, 180, 270))
            if shown.split() != label.split():
                raise ValueError("cannot verify appearance text: "+name)


def verify(doc, changes, untouched, *, final, pages):
    fields = index(doc, selected=pages)
    checked = dict(changes)
    for name, expected in untouched.items():
        record = fields.get(name)
        if not record or snapshot(record) != expected:
            raise ValueError("unselected field changed: "+name)
        if not final:
            continue
        value = inherited(record.raw, "/V")
        if record.kind == "/Ch":
            verify_choice(doc, name, record, value, final)
        if record.kind == "/Btn":
            if record.flags & 65536:
                continue  # Push buttons have no persistent selection.
            if not value and any(get(w, "/AS") not in (None, "/Off") for _, w in record.widgets):
                raise ValueError("button appearance without a value: "+name)
        if value:
            checked[name] = value
    for name, expected in checked.items():
        record = fields.get(name)
        if (not record or not record.linked or record.issues or not record.widgets
                or inherited(record.raw, "/V") != expected):
            raise ValueError("could not verify field "+name)
        if record.kind == "/Btn" and expected != "/Off" and not any(
                expected in states(widget) for _, widget in record.widgets):
            raise ValueError("button appearance mismatch: "+name)
        if name in changes and record.kind == "/Ch":
            verify_choice(doc, name, record, expected, final)
        for number, widget in record.widgets:
            if issue := visibility_issue(doc.pages[number-1], widget):
                raise ValueError(f"{name}: {issue}")
            normal = get(get(widget, "/AP", {}), "/N")
            if record.kind == "/Btn":
                selected = expected if expected in states(widget) else "/Off"
                if widget.get("/AS") != selected:
                    raise ValueError("button appearance mismatch: "+name)
                normal = get(normal, selected)
                if selected == "/Off":
                    continue  # An unselected button can legitimately have a blank appearance.
            if not hasattr(normal, "get_data"):
                raise ValueError("missing appearance: "+name)
            if expected and not normal.get_data().strip():
                raise ValueError("empty appearance: "+name)
            appearance_placement(widget, normal)
            if name in changes and record.kind in ("/Tx", "/Ch") and expected:
                from pypdf.generic import ContentStream
                ops = ContentStream(normal, doc).operations
                sizes = (float(args[1]) for args, op in ops if op == b"Tf")
                review_size(min(sizes, default=None), f"page {number}, field {name}")
    if final:
        verify_saved_text(doc, fields)
