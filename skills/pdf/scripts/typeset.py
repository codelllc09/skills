"""Typeset measured text and native PDF appearances."""
from io import BytesIO
from itertools import groupby
import math
from pathlib import Path

from pypdf import PdfReader
from pypdf.generic import (
    ArrayObject, DecodedStreamObject, DictionaryObject, NameObject as Key, NumberObject, RectangleObject,
    TextStringObject,
)
from forms import (
    appearance_placement, dictionaries, get, inherited, orient_appearance, states,
    REVIEW_PT, review_size, text_style, visibility_issue, widget_layout,
)
from placement import entries_by_page, overlaps, sheet


def font_name(path, name="Entry"):
    if path is None:
        return "Helvetica"
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont, TTFError
    try:
        pdfmetrics.registerFont(TTFont(name, str(Path(path).resolve(strict=True))))
    except TTFError as exc:
        raise ValueError("expected an embeddable TrueType font") from exc
    return name


def character_font(font):
    from reportlab.pdfbase import pdfmetrics
    names = font if isinstance(font, tuple) else (font,)
    fonts = [(name, pdfmetrics.getFont(name).face.charToGlyph) for name in names if name != "Helvetica"]

    def face(c):
        for name, glyphs in fonts:
            if glyphs.get(ord(c)):
                return name
        if 32 <= ord(c) <= 126:
            return "Helvetica"
        raise ValueError("use --font with a TrueType font covering all non-ASCII characters")

    return face


def valid_size(size):
    from reportlab.lib.rl_accel import fp_str
    if type(size) not in (int, float) or not 0 < size < math.inf:
        raise ValueError("expected a positive font size")
    if size < 1 and float(fp_str(size)) == 0:
        raise ValueError("font size would serialize as zero")
    return size


def put_text(canvas, font, text, rect, align=0, requested=None, *, preferred=0, selected=False, inset=2):
    from reportlab.pdfbase import pdfmetrics
    x, y, w, h = rect
    if not isinstance(text, str) or any(ord(c) < 32 for c in text):
        raise ValueError("expected single-line text")
    if not text:
        return
    spans = [(name, "".join(chars)) for name, chars in groupby(text, key=character_font(font))]
    metrics = [pdfmetrics.getAscentDescent(name, 1) for name in {n for n, _ in spans}]
    ascent, descent = max(m[0] for m in metrics), min(m[1] for m in metrics)
    length = sum(pdfmetrics.stringWidth(s, name, 1) for name, s in spans)
    if length <= 0 or ascent <= descent:
        raise ValueError("cannot measure entry")
    limit = min((w-2*inset)/length, (h-2*inset)/(ascent-descent))
    if limit <= 0:
        raise ValueError("entry would overflow the box")
    size = valid_size(min(limit, preferred or 12, 12) if requested is None else requested)
    if size > limit+1e-6:
        raise ValueError("entry would overflow the box")
    if align not in (0, 1, 2):
        raise ValueError("unsupported alignment")
    x += inset + (w-2*inset-length*size) * (align/2)
    y += (h - (ascent+descent)*size)/2
    draw_line(canvas, spans, size, x, y, int(selected))
    return size


def draw_line(canvas, spans, size, x, y, ink=0):
    canvas.setFillColorRGB(ink, ink, ink)
    line = canvas.beginText(x, y)
    for name, value in spans:
        line.setFont(name, size)
        line.textOut(value)
    canvas.drawText(line)


def wrapped_lines(text, widths, room, capacity):
    """Prefer word and CJK breaks. Only split a long token when it cannot fit."""
    from unicodedata import east_asian_width
    lines = []
    for paragraph in text.split("\n"):
        if not paragraph:
            lines.append("")
        start = 0
        while start < len(paragraph):
            if len(lines) >= capacity:
                return None
            end = split = start
            used = 0
            while end < len(paragraph) and used+widths[paragraph[end]] <= room:
                ch = paragraph[end]
                used += widths[ch]
                end += 1
                if end == len(paragraph):
                    break
                following = paragraph[end]
                wide = east_asian_width(ch) in "WF" or east_asian_width(following) in "WF"
                if ch.isspace() or (wide and ch not in "（【《“‘" and following not in "，。、；：！？）】》”’"):
                    split = end
            if end == start:
                return None
            if end < len(paragraph) and not paragraph[end].isspace() and split > start:
                end = split
            lines.append(paragraph[start:end].rstrip())
            start = end
            while start < len(paragraph) and paragraph[start] == " ":
                start += 1
    return lines if len(lines) <= capacity else None


def put_multiline(canvas, font, text, w, h, align, preferred):
    from reportlab.pdfbase import pdfmetrics
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if any(ord(c) < 32 and c != "\n" for c in text):
        raise ValueError("use plain text with line breaks in multiline fields")
    if not text.strip():
        return
    face = character_font(font)
    faces = {c: face(c) for c in set(text)-{"\n"}}
    widths = {c: pdfmetrics.stringWidth(c, name, 1) for c, name in faces.items()}
    metrics = [pdfmetrics.getAscentDescent(name, 1) for name in set(faces.values())]
    pitch = max(1.25, max(m[0] for m in metrics)-min(m[1] for m in metrics)+0.15)
    start = preferred or 12
    for size in [start] + [p/2 for p in range(24, 0, -1) if p/2 < start]:
        leading = pitch*size
        lines = wrapped_lines(text, widths, (w-8)/size, int((h-8)/leading))
        if lines is not None:
            for i, line in enumerate(lines, 1):
                put_text(canvas, font, line, (4, h-4-i*leading, w-8, leading), align, size, inset=0)
            return size
    raise ValueError("multiline entry would overflow the field")


def set_color(canvas, color, fill):
    if not color:
        return False
    if len(color) == 1:
        canvas.setFillGray(*color) if fill else canvas.setStrokeGray(*color)
    elif len(color) == 3:
        canvas.setFillColorRGB(*color) if fill else canvas.setStrokeColorRGB(*color)
    elif len(color) == 4:
        canvas.setFillColorCMYK(*color) if fill else canvas.setStrokeColorCMYK(*color)
    else:
        raise ValueError("invalid widget color")
    return True


def field_frame(widget, border=1):
    from reportlab.pdfgen.canvas import Canvas
    w, h, _ = widget_layout(widget)
    style = get(widget, "/MK", {})
    if w <= 0 or h <= 0:
        raise ValueError("invalid field rectangle")
    buffer = BytesIO()
    canvas = Canvas(buffer, pagesize=(w, h))
    fill = set_color(canvas, get(style, "/BG"), True)
    stroke = border != 0 and set_color(canvas, get(style, "/BC"), False)
    if fill or stroke:
        if not 0 <= border < min(w, h)/2:
            raise ValueError("invalid field border width")
        if stroke:
            canvas.setLineWidth(border)
        canvas.rect(border/2, border/2, w-border, h-border, fill=int(fill), stroke=int(stroke))
    return canvas, buffer, w, h


def appearance(writer, widget, font, text, align, comb=0, *, rows=None):
    canvas, buffer, w, h = field_frame(widget)
    canvas.addLiteral("/Tx BMC")
    style, match = text_style(get(writer.root_object, "/AcroForm"), widget)
    preferred = float(match[2]) if match else 0
    if rows is not None:
        count, items = rows
        height = (h-4)/count
        for i, (label, selected) in enumerate(items):
            rect = (2, h-2-(i+1)*height, w-4, height)
            if selected:
                canvas.setFillColorRGB(0.12, 0.29, 0.52)
                canvas.rect(*rect, fill=1, stroke=0)
            put_text(canvas, font, label, rect, align, preferred=preferred, selected=selected)
    elif inherited(widget, "/FT") == "/Tx" and int(inherited(widget, "/Ff", 0)) & 4096:
        size = put_multiline(canvas, font, text, w, h, align, preferred)
        if size and match and size != preferred:
            # Readers reflow edited text using /DA, independently of the stored stream.
            widget[Key("/DA")] = TextStringObject(style[:match.start(2)]+f"{size:g}"+style[match.end(2):])
    elif comb:
        if comb < len(text) or comb <= 0 or align not in (0, 1, 2):
            raise ValueError("invalid comb length or alignment")
        offset = (comb-len(text))*align//2
        for i, ch in enumerate(text, offset):
            put_text(canvas, font, ch, (i*w/comb, 0, w/comb, h), 1, preferred=preferred)
    else:
        put_text(canvas, font, text, (0, 0, w, h), align, preferred=preferred)
    canvas.addLiteral("EMC")
    normal = form_stream(writer, canvas, buffer, w, h)
    orient_appearance(widget, normal)
    widget[Key("/AP")] = DictionaryObject({Key("/N"): writer._add_object(normal)})


def form_stream(writer, canvas, buffer, w, h):
    canvas.showPage()
    canvas.save()
    page = PdfReader(buffer).pages[0]
    stream = DecodedStreamObject()
    stream.set_data(page.get_contents().get_data())
    stream[Key("/Type")] = Key("/XObject")
    stream[Key("/Subtype")] = Key("/Form")
    stream[Key("/BBox")] = RectangleObject([0, 0, w, h])
    stream[Key("/Resources")] = page["/Resources"].clone(writer)
    return stream


def button_appearance(writer, widget, state):
    ap = get(widget, "/AP", {})
    normal = get(ap, "/N", {})
    existing = get(normal, state)
    if existing is not None:
        return existing
    # Check boxes can omit the off state (ISO 32000-1, 12.7.4.2.3).
    # Give readers and print copies the same undecorated frame, without
    # changing any shared states or inventing a missing selection mark.
    if (state != "/Off" or not states(widget) or inherited(widget, "/FT") != "/Btn"
            or int(inherited(widget, "/Ff", 0)) & (32768 | 65536)):
        raise ValueError("missing button appearance")
    border = get(widget, "/BS")
    legacy = get(widget, "/Border", [0, 0, 1]) if border is None else [0, 0, 1]
    if get(border, "/S", "/S") != "/S" or len(legacy) != 3 or any(legacy[:2]):
        raise ValueError("missing off appearance for a styled checkbox")
    canvas, buffer, w, h = field_frame(widget, float(get(border, "/W", legacy[2])))
    frame = form_stream(writer, canvas, buffer, w, h)
    orient_appearance(widget, frame)
    ap, normal = DictionaryObject(ap), DictionaryObject(normal)
    normal[Key("/Off")] = writer._add_object(frame)
    ap[Key("/N")] = normal
    widget[Key("/AP")] = ap
    return frame


def list_appearances(writer, record, font, labels, indices):
    # The scroll position belongs to the field, even when its widgets differ in size.
    counts = [max(1, int((widget_layout(w)[1]-4)/14)) for _, w in record.widgets]
    first = max(0, indices[-1]-min(counts)+1)
    top = max(first, min(indices[0], int(get(record.raw, "/TI", 0))))
    record.raw[Key("/TI")] = NumberObject(top)
    selected = set(indices)
    for (_, widget), count in zip(record.widgets, counts):
        items = [(labels[i], i in selected) for i in range(top, min(top+count, len(labels)))]
        appearance(writer, widget, font, "", inherited(widget, "/Q", 0), rows=(count, items))


def custom_fields(writer, fields, updates, path):
    font = font_name(path)
    for name, value in updates.items():
        record = fields[name]
        field = record.raw
        if record.kind == "/Btn":
            if record.flags & 65536:
                raise ValueError("push buttons are not input fields")
            if record.flags & 32768 and not record.flags & 33554432 and sum(
                    value in states(w) for _, w in record.widgets) > 1:
                raise ValueError("ambiguous radio button")
            field[Key("/V")] = Key(value)
            for _, widget in record.widgets:
                state = value if value in states(widget) else "/Off"
                button_appearance(writer, widget, state)
                widget[Key("/AS")] = Key(state)
            continue
        comb = 0
        if record.kind == "/Tx":
            if record.flags & (8192 | 1048576 | 33554432):
                raise ValueError("custom appearance requires plain text")
            if record.flags & 16777216:
                comb = int(inherited(field, "/MaxLen", 0))
                if record.flags & 4096 or comb <= 0:
                    raise ValueError("comb field has no valid maximum length")
        field[Key("/V")] = (ArrayObject(map(TextStringObject, value))
                            if isinstance(value, list) else TextStringObject(value))
        labels = record.labels
        if record.kind == "/Ch":
            selected = set(value) if isinstance(value, list) else {value}
            indices = [i for i, key in enumerate(labels) if key in selected]
            if "/I" in field or record.flags & 2097152:
                field[Key("/I")] = ArrayObject(map(NumberObject, indices))
            if record.listbox:
                list_appearances(writer, record, font, list(labels.values()), indices)
                continue
        for _, widget in record.widgets:
            appearance(writer, widget, font, labels.get(value, value), inherited(widget, "/Q", 0), comb)
    writer.set_need_appearances_writer(False)


def paint(writer, page, layers):
    """Append Form XObjects without replacing streams or resources shared by other pages."""
    resources = DictionaryObject(get(page, "/Resources", {}))
    objects = DictionaryObject(get(resources, "/XObject", {}))
    resources[Key("/XObject")] = objects
    page[Key("/Resources")] = resources
    commands = []
    for i, (layer, matrix) in enumerate(layers):
        name = f"/Entry{i}"
        while name in objects:
            name += "_"
        objects[Key(name)] = writer._add_object(layer)
        transform = " ".join(f"{v:.8f}" for v in matrix)
        commands.append(f"q {transform} cm {name} Do Q")

    # Restore the initial graphics state before painting. Footer transforms
    # and clipping paths at the end of the original page must not carry over.
    contents = ArrayObject()
    original = get(page, "/Contents")
    if original is not None:
        start = DecodedStreamObject()
        start.set_data(b"q\n")
        contents.append(writer._add_object(start))
        contents.extend(original if isinstance(original, list) else [page.raw_get("/Contents")])
        commands.insert(0, "Q")
    end = DecodedStreamObject()
    end.set_data(("\n" + "\n".join(commands) + "\n").encode("ascii"))
    contents.append(writer._add_object(end))
    page[Key("/Contents")] = contents


def flatten(writer):
    """Paint each widget's selected appearance at its rectangle, then remove only widgets."""
    for page in writer.pages:
        layers = []
        for widget in dictionaries(get(page, "/Annots", [])):
            if widget.get("/Subtype") != "/Widget":
                continue
            if issue := visibility_issue(page, widget):
                raise ValueError(issue+"; review before printing")
            normal = widget["/AP"]["/N"]
            if not hasattr(normal, "get_data"):
                normal = button_appearance(writer, widget, widget.get("/AS", "/Off"))
            layers.append((normal, appearance_placement(widget, normal)))
        if layers:
            paint(writer, page, layers)
    writer.remove_annotations(subtypes="/Widget")
    writer.root_object.pop("/AcroForm", None)


def glyph_metrics(font, paths):
    """Cache single-glyph advances and ink bounds for this overlay only."""
    from functools import lru_cache
    from PIL import ImageFont
    from reportlab.pdfbase import pdfmetrics
    face = character_font(font)
    em = 256
    fonts = {name: ImageFont.truetype(str(p), em, layout_engine=ImageFont.Layout.BASIC)
             for name, p in zip(font, paths or ())}

    @lru_cache(maxsize=2048)
    def measure(c):
        name = face(c)
        if name == "Helvetica":
            # Viewer substitutes can exceed the standard font's reported ascent.
            # Measure and embed the same face for the ASCII fallback in fit mode.
            name = "FitLatin"
            if name not in fonts:
                import reportlab
                path = Path(reportlab.__file__).parent/"fonts/Vera.ttf"
                font_name(path, name)
                fonts[name] = ImageFont.truetype(str(path), em, layout_engine=ImageFont.Layout.BASIC)
        advance = pdfmetrics.stringWidth(c, name, 1)
        if c.isspace():
            return name, advance, None
        # Measure ink from the baseline, including overhangs and excluding side bearings.
        mask, (x, y) = fonts[name].getmask2(c, mode="L", anchor="ls")
        bounds = mask.getbbox()
        if not bounds:
            raise ValueError("entry contains an invisible glyph")
        l, t, r, b = bounds
        return name, advance, ((x+l)/em, -(y+b)/em, (x+r)/em, -(y+t)/em)

    return measure


def line_ink(value, metrics):
    left = right = pos = 0
    first = True
    for c in value:
        _, advance, ink = metrics[c]
        if ink:
            left = pos+ink[0] if first else min(left, pos+ink[0])
            right = max(right, pos+ink[2])
            first = False
        pos += advance
    return left, right


def fit_options(requested):
    modes = ((False, 1), (True, 1), (False, .8), (True, .8))
    if requested is not None:
        sizes = [valid_size(requested)]
    else:
        sizes = [n/2 for n in range(24, 2*REVIEW_PT-1, -1)]
    for wrap, scale in modes:
        yield wrap, scale, sizes
    if requested is None:
        # Exhaust normal layouts first. Below the guide, prefer the largest fit.
        for n in range(2*REVIEW_PT-1, 0, -1):
            for wrap, scale in modes:
                yield wrap, scale, (n/2,)


def fit_entry(canvas, entry, rect, measure, occupied):
    """Try smaller sizes before wrapping or condensing. Commit only a collision-free plan."""
    x, y, w, h = rect
    text = entry["text"]
    align = entry.get("align", 0)
    if not isinstance(text, str) or any(ord(c) < 32 and c != "\n" for c in text):
        raise ValueError("expected plain text")
    if align not in (0, 1, 2):
        raise ValueError("unsupported alignment")
    if not text.strip():
        return
    metrics = {c: measure(c) for c in dict.fromkeys(text) if c != "\n"}
    widths = {c: m[1] for c, m in metrics.items()}
    inks = [m[2] for m in metrics.values() if m[2]]
    ascent = max(i[3] for i in inks)
    descent = min(i[1] for i in inks)
    depth = ascent-descent
    pitch = max(1.15, depth+0.15)
    collision = False
    for wrap, min_scale, sizes in fit_options(entry.get("size")):
        for size in sizes:
            capacity = 1+math.floor((h/size-depth)/pitch)
            if capacity < (2 if wrap else 1):
                continue
            lines = (wrapped_lines(text, widths, w/(size*min_scale), capacity)
                     if wrap else text.split("\n"))
            if not lines or len(lines) > capacity:
                continue
            baseline = y+(h+((len(lines)-1)*pitch-ascent-descent)*size)/2
            plan = []
            for i, value in enumerate(lines):
                if not value.strip():
                    continue
                l, r = line_ink(value, metrics)
                length = (r-l)*size
                if length <= 0 or length*min_scale > w:
                    break
                width = min(w, length)
                scale = width/length
                left = x+(w-width)*align/2
                base = baseline-i*pitch*size
                box = left, base+descent*size, left+width, base+ascent*size
                if overlaps(box, occupied):
                    collision = True
                    break
                plan.append((value, left-l*size*scale, base, scale, box))
            else:
                for value, start, base, scale, box in plan:
                    occupied.append(box)
                    canvas.saveState()
                    canvas.translate(start, base)
                    canvas.scale(scale, 1)
                    runs = groupby(value, key=lambda c: metrics[c][0])
                    draw_line(canvas, [(name, "".join(chars)) for name, chars in runs], size, 0, 0)
                    canvas.restoreState()
                return size
    if collision:
        raise ValueError("overlapping entries after fitting")
    raise ValueError("entry would overflow the box")


def overlay(writer, items, paths, *, fit=False):
    """Use cropped, displayed page coordinates, in points from the top left."""
    from reportlab.pdfgen.canvas import Canvas
    font = tuple(font_name(p, f"Entry{i}") for i, p in enumerate(paths or ()))
    if fit:
        measure = glyph_metrics(font, paths)
    for number, entries in entries_by_page(writer, items, defer_overlap=fit).items():
        page = writer.pages[number-1]
        width, height, matrix = sheet(page)
        buffer = BytesIO()
        canvas = Canvas(buffer, pagesize=(width, height))
        occupied = []
        for index, entry in enumerate(entries, 1):
            l, top, r, bottom = map(float, entry["box"])
            if "text" not in entry:
                raise ValueError(f"page {number}, entry {index}: missing text")
            rect = l, height-bottom, r-l, bottom-top
            location = f"page {number}, entry {index}"
            try:
                if fit:
                    size = fit_entry(canvas, entry, rect, measure, occupied)
                else:
                    size = put_text(canvas, font, entry["text"], rect, entry.get("align", 0), entry.get("size"))
            except ValueError as exc:
                raise ValueError(f"{location}: {exc}") from exc
            review_size(size, location)
        layer = form_stream(writer, canvas, buffer, width, height)
        paint(writer, page, [(layer, matrix)])
