"""Convert PDF user space to the cropped, rotated view used for placement."""
import math


def bounds(rect):
    x, y, r, t = map(float, rect)
    if not all(map(math.isfinite, (x, y, r, t))):
        raise ValueError("invalid PDF rectangle")
    return min(x, r), min(y, t), max(x, r), max(y, t)


def visible(page):
    x, y, r, t = bounds(page.mediabox)
    a, b, c, d = bounds(page.cropbox)
    box = max(x, a), max(y, b), min(r, c), min(t, d)
    if box[0] >= box[2] or box[1] >= box[3]:
        raise ValueError("empty visible page")
    return box


def display_box(rect, frame, rotation):
    """Top-left coordinates after clockwise page rotation."""
    x, y, r, t = bounds(rect)
    left, bottom, right, top = frame
    match rotation % 360:
        case 0:
            return [x-left, top-t, r-left, top-y]
        case 90:
            return [y-bottom, x-left, t-bottom, r-left]
        case 180:
            return [right-r, y-bottom, right-x, t-bottom]
        case 270:
            return [top-t, right-r, top-y, right-x]
        case _:
            raise ValueError("page rotation must be a multiple of 90")


def sheet(page):
    """Size and transform of a bottom-left-origin overlay in the displayed view."""
    return frame_layout(visible(page), page.rotation)


def frame_layout(frame, rotation):
    """Return local dimensions and the quarter turn into PDF user space."""
    left, bottom, right, top = frame
    _, _, width, height = display_box(frame, frame, rotation)
    matrix = {
        0: (1, 0, 0, 1, left, bottom),
        90: (0, 1, -1, 0, right, bottom),
        180: (-1, 0, 0, -1, right, top),
        270: (0, -1, 1, 0, left, top),
    }[rotation % 360]
    return width, height, matrix


def guides(rectangles, shapes, lines):
    """Suggest outlined squares and rows between rules with matching spans."""
    squares = []
    for box, shape in zip(rectangles, shapes, strict=True):
        l, t, r, b = box
        w, h = r-l, b-t
        if (shape.get("stroke") and not shape.get("fill") and 7 <= min(w, h)
                and max(w, h) <= 24 and abs(w-h) <= 0.12*max(w, h)):
            squares.append(box)
    rules = {}
    for l, t, r, b in lines:
        if b-t <= 0.5 and r-l >= 36:
            rules.setdefault((round(l), round(r)), set()).add(round((t+b)/2, 2))
    rows = []
    for (l, r), positions in rules.items():
        levels = sorted(positions)
        rows.extend([l, top, r, bottom] for top, bottom in zip(levels, levels[1:]) if bottom-top >= 7)
    return dict(squares=sorted(squares, key=lambda b: (b[1], b[0])),
                rows=sorted(rows, key=lambda b: (b[1], b[0])))


def layout(page, *, suggest=False):
    # pdfplumber reports objects in the rotated MediaBox. Rotate the raw
    # CropBox in that same frame before subtracting its top-left corner.
    raw = page.page_obj
    l, t, r, b = display_box(visible(raw), bounds(raw.mediabox), page.rotation)
    x, y = page.mediabox[:2]
    view = page.crop((x+l, y+t, x+r, y+b))

    def box(obj):
        return [round(obj[k]-offset, 2) for k, offset in
                (("x0", x+l), ("top", y+t), ("x1", x+l), ("bottom", y+t))]

    result = dict(page=page.page_number, size=[r-l, b-t],
                  words=[dict(text=w["text"], box=box(w)) for w in view.extract_words()],
                  rectangles=[box(o) for o in view.rects], lines=[box(o) for o in view.lines])
    if suggest:
        result["guides"] = guides(result["rectangles"], view.rects, result["lines"])
    return result


def overlaps(box, boxes):
    l, top, r, bottom = box
    return any(max(l, x) < min(r, u) and max(top, y) < min(bottom, v) for x, y, u, v in boxes)


def entries_by_page(doc, items, selected=None, *, defer_overlap=False):
    """Validate page bounds and check overlap here unless typesetting checks the ink."""
    if not isinstance(items, list) or not items:
        raise ValueError("provide a nonempty JSON array of entries")
    groups = {}
    for item in items:
        if not isinstance(item, dict) or set(item) - {"page", "box", "text", "size", "align"}:
            raise ValueError("unexpected overlay key")
        number = item.get("page")
        if type(number) is not int or not 1 <= number <= len(doc.pages):
            raise ValueError("page out of range")
        if selected is not None and number not in selected:
            continue
        groups.setdefault(number, []).append(item)
    for number, entries in groups.items():
        width, height, _ = sheet(doc.pages[number-1])
        boxes = []
        for entry in entries:
            if not isinstance(entry.get("box"), list) or len(entry["box"]) != 4:
                raise ValueError(f"page {number}: expected four box coordinates")
            l, top, r, bottom = map(float, entry["box"])
            if not (0 <= l < r <= width and 0 <= top < bottom <= height):
                raise ValueError(f"page {number}: box outside visible page")
            if not defer_overlap and overlaps((l, top, r, bottom), boxes):
                raise ValueError(f"page {number}: overlapping entries")
            boxes.append((l, top, r, bottom))
    return groups


def draw_marks(image, width, height, boxes):
    """Put numbered outlines on the rendered copy, without painting entry values."""
    from PIL import ImageDraw, ImageFont
    draw = ImageDraw.Draw(image)
    sx, sy = image.width/width, image.height/height
    stroke = max(1, round(sx))
    font = ImageFont.load_default(size=max(11, round(8*sx)))
    color = "#C22948"
    for i, entry in enumerate(boxes, 1):
        entry["id"] = i
        l, t, r, b = (round(p*s) for p, s in zip(entry["box"], (sx, sy, sx, sy)))
        draw.rectangle((l, t, r, b), outline=color, width=stroke)
        label = str(i)
        x0, y0, x1, y1 = draw.textbbox((0, 0), label, font=font)
        w, h = x1-x0+4*stroke, y1-y0+4*stroke
        x = l-w if l >= w else l
        y = max(0, min(t, image.height-h))
        draw.rectangle((x, y, x+w, y+h), fill=color)
        draw.text((x+2*stroke-x0, y+2*stroke-y0), label, fill="white", font=font)


def draw_grid(image, width, height):
    """Put point rulers outside the scan. Measure from the visible page, not the margin."""
    from PIL import Image, ImageDraw, ImageFont
    sx, sy = image.width/width, image.height/height
    size = max(10, min(24, round(8*min(sx, sy))))
    font = ImageFont.load_default(size=size)
    step = 50 if min(sx, sy)*50 >= size*3.5 else 100
    dx = math.ceil(font.getlength("0"*max(3, len(str(int(height))))))+8
    dy = size+8
    if (image.width+2*dx)*(image.height+2*dy) > 36_000_000:
        raise ValueError("large grid: use a lower --dpi")
    result = Image.new("RGB", (image.width+2*dx, image.height+2*dy), "#f1f6fa")
    result.paste(image, (dx, dy))
    draw = ImageDraw.Draw(result, "RGBA")
    for vertical, length, scale in ((True, width, sx), (False, height, sy)):
        for pt in range(0, int(length)+1, 10):
            pos = round(pt*scale)
            if vertical:
                line = dx+pos, dy, dx+pos, dy+image.height-1
                labels = ((dx+pos, dy/2), (dx+pos, dy*1.5+image.height))
            else:
                line = dx, dy+pos, dx+image.width-1, dy+pos
                labels = ((dx/2, dy+pos), (dx*1.5+image.width, dy+pos))
            major = pt % step == 0
            draw.line(line, fill=(12, 131, 206, 105 if major else 37))
            if major:
                for point in labels:
                    draw.text(point, str(pt), fill="#164975", font=font, anchor="mm")
    return result, (dx, dy)
