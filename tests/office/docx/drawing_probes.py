"""Public picture and object exercises. Check the resulting package independently of the editor."""
from probes import DOC, W, plain, require

WP = "{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
V = "{urn:schemas-microsoft-com:vml}"


def examples(add):
    def picture(n, cmd, args, exp):
        add(n, "drawings "+cmd, [1, *args], "drawing", ("picture", exp))

    def layout(n, *actions, compound=False):
        flags = []
        for cmd, arg in actions:
            if cmd == "arrange":
                ids = [2, 1, 3] if arg in ("forward", "backward", "back", "front") else [1, 2, 3]
                flags.append([*ids, "--mode", arg])
            else:
                index = 3 if compound and cmd == "position" and n in (52, 53) else 2 if compound and cmd == "transform" else 1
                flags.append([index, *arg.split()])
        entry = " → ".join("drawings "+cmd for cmd, _ in actions)
        add(n, entry, flags[0] if len(flags) == 1 else flags, "drawing", ("layout", actions),
            track="compositional" if compound else "atomic")

    for n, aspect in enumerate("16:10 16:9 1:1 2:3 3:2 3:4 3:5 4:3 4:5 5:3 5:4".split(), 238):
        picture(n, "crop", ["--ratio", aspect], aspect)
    for n, mode in ((249, "fill"), (250, "fit")):
        picture(n, "crop", ["--mode", mode], mode)
    picture(251, "reset", [], "reset")
    picture(252, "reset", ["--original-size"], "original")
    for n, mode in enumerate("space-h space-v forward front backward back bottom center left middle right top".split(), 518):
        layout(n, ("arrange", mode))
    for n, op in enumerate(("flip-h", "flip-v", "left", "right"), 532):
        layout(n, ("transform", op))
    for n, pos in enumerate(("right bottom", "center center", "center top", "left top"), 536):
        layout(n, ("position", pos))
    for n, wrap in enumerate(("behind", "front", "inline", "square", "through", "tight", "top-bottom"), 540):
        layout(n, ("wrap", wrap))
    for n, side in enumerate(("center", "left", "middle", "top"), 24):
        layout(n, ("arrange", side), ("arrange", "space-v" if n < 26 else "space-h"), compound=True)
    layout(28, ("transform", "left"), ("arrange", "space-v"), compound=True)
    layout(29, ("transform", "right"), ("arrange", "space-h"), compound=True)
    layout(51, ("transform", "right"), ("arrange", "top"), ("arrange", "space-h"), compound=True)
    layout(52, ("position", "right bottom"), ("arrange", "right"), compound=True)
    layout(53, ("position", "center top"), ("arrange", "top"), compound=True)
    for n, (op, side) in enumerate((("left", "left"), ("left", "right"), ("right", "bottom"), ("right", "top")), 54):
        layout(n, ("transform", op), ("arrange", side), compound=True)
    for n, wrap, pos in [(58, "square", "center top"), (59, "tight", "left top")]:
        layout(n, ("wrap", wrap), ("position", pos), compound=True)


def size(frame):
    return tuple(int(frame.find(WP+"extent").get(attr)) for attr in ("cx", "cy"))


def frame_nodes(doc):
    return list(doc.iter(WP+"inline", WP+"anchor"))


def picture(z, old, frame, mode):
    from docx.image.image import Image
    media, = [name for name in z.namelist() if name.startswith("word/media/")]
    img = Image.from_blob(z.read(media))
    iw, ih = img.px_width, img.px_height
    w, h = size(frame)
    ext = frame.find(".//"+A+"xfrm/"+A+"ext")
    require((w, h) == (int(ext.get("cx")), int(ext.get("cy"))), "frame size mismatch")
    src = frame.find(".//"+A+"srcRect")
    if mode in ("reset", "original"):
        require(src is None and not any(frame.iter(A+"lum", A+"outerShdw", A+"innerShdw")), "effects remain")
        want = size(old) if mode == "reset" else (iw*9525, ih*9525)
        require((w, h) == want, "wrong reset size")
        return
    if ":" in mode:
        a, b = map(int, mode.split(":"))
        require(abs(w*b-h*a) <= max(a, b) and w <= size(old)[0] and h <= size(old)[1]
                and (w == size(old)[0] or h == size(old)[1]), "wrong aspect ratio or scale")
    else:
        require(size(old) == (w, h), "frame changed")
    left, right, top, bottom = (int(src.get(k, "0")) if src is not None else 0 for k in "lrtb")
    require(left == right and top == bottom and left*top == 0, "crop not centered")
    require((left+top < 0 if mode == "fit" else left+top >= 0), "wrong fit/fill")
    visible = iw*(100000-left-right)/(ih*(100000-top-bottom))
    require(abs(visible-w/h) < 0.0001, "cropped picture distorted")


def coords(doc, axis, transforms=None):
    result = []
    rotated = frame_nodes(transforms if transforms is not None else doc)
    for frame, final in zip(frame_nodes(doc), rotated, strict=True):
        pos = frame.find(WP+"position"+axis)
        length = size(frame)[axis == "V"]
        if pos.find(WP+"posOffset") is not None:
            start = int(pos.findtext(WP+"posOffset"))
        else:
            require(pos.get("relativeFrom") == "margin", "wrong reference frame")
            section = next(doc.iter(W+"sectPr"))
            dim, a, b = ("w", "left", "right") if axis == "H" else ("h", "top", "bottom")
            m = section.find(W+"pgMar")
            width = int(section.find(W+"pgSz").get(W+dim)) - int(m.get(W+a)) - int(m.get(W+b))
            factor = {"top": 0, "left": 0, "center": .5, "right": 1, "bottom": 1}
            start = round(factor[pos.findtext(WP+"align")]*(635*width-length))
        angle = int(final.find(".//"+A+"xfrm").get("rot", 0))
        require(angle % 5400000 == 0, "unexpected non-orthogonal rotation")
        extent = size(frame)[axis == "H"] if angle % 10800000 else length
        center = start+length/2
        result.append((center-extent/2, center+extent/2))
    return result


def arrangement(before, after, mode, positioned):
    if mode in {"forward", "front", "backward", "back"}:
        heights = [[int(f.get("relativeHeight")) for f in frame_nodes(doc)] for doc in (before, after)]
        require(sorted(heights[0]) == sorted(heights[1]), "layer range changed")
        want = max if mode in ("forward", "front") else min
        require(heights[1][1] == want(heights[0]), "wrong stacking order")
        for axis in "HV":
            require(coords(before, axis) == coords(after, axis), "restacking moved a shape")
        return
    axis = "H" if mode in ("left", "right", "center", "space-h") else "V"
    old, new = coords(before, axis, after), coords(after, axis)
    if mode.startswith("space-"):
        a, b, c = sorted(new)
        require(abs((b[0]-a[1])-(c[0]-b[1])) <= 1, "unequal spacing")
        require(a == min(old) and c == max(old), "distribution moved an endpoint")
    else:
        if mode in ("left", "top"):
            vals = [p[0] for p in new]
            target = min(old)[0]
        elif mode in ("right", "bottom"):
            vals = [p[1] for p in new]
            target = max(p[1] for p in old)
        else:
            vals = [(x+y)/2 for x, y in new]
            target = (min(old)[0]+max(p[1] for p in old))/2
        require(max(vals)-min(vals) <= 1, "shapes not aligned")
        if not positioned:
            require(abs(vals[0]-target) <= 1, "wrong alignment anchor")


def wrap(frame, mode):
    tags = [n for n in frame if n.tag.startswith(WP+"wrap")]
    if mode == "inline":
        require(frame.tag == WP+"inline" and not tags and frame.find(WP+"positionH") is None, "floating object")
        return
    names = {"front": "None", "behind": "None", "tight": "Tight", "through": "Through",
             "top-bottom": "TopAndBottom", "square": "Square"}
    require(len(tags) == 1 and tags[0].tag == WP+"wrap"+names[mode], "wrong text wrap")
    require(frame.get("behindDoc") == str(int(mode == "behind")), "wrong text layer")
    if mode in ("tight", "through"):
        polygon = tags[0].find(WP+"wrapPolygon")
        points = [(int(n.get("x")), int(n.get("y"))) for n in polygon]
        require(len(set(points)) >= 12 and points[0] == points[-1]
                and all(0 <= min(p) <= max(p) <= 21600 for p in points), "bad wrap path")


def check(z, before, after, changed, exp):
    family, goal = exp
    require(changed == {DOC} and plain(before) == plain(after), "media, links or text changed")
    original, frames = frame_nodes(before), frame_nodes(after)
    names = lambda rows: [f.find(WP+"docPr").get("name") for f in rows]
    require(names(original) == names(frames), "objects changed")
    if family == "picture":
        picture(z, original[0], frames[0], goal)
        return
    require(list(map(size, original)) == list(map(size, frames)), "size changed")
    require(len(list(before.iter(V+"shape", V+"rect"))) == len(list(after.iter(V+"shape", V+"rect"))),
            "fallback lost")
    actions = dict(goal)
    for cmd, arg in goal:
        if cmd == "arrange":
            arrangement(before, after, arg, "position" in actions)
        elif cmd == "wrap":
            wrap(frames[0], arg)
        elif cmd == "position":
            frame = frames[-1]
            for axis, side in zip("HV", arg.split(), strict=True):
                node = frame.find(WP+"position"+axis)
                require(node.get("relativeFrom") == "margin" and node.findtext(WP+"align") == side,
                        "wrong margin preset")
        elif cmd == "transform":
            node = frames[len(frames)//2].find(".//"+A+"xfrm")
            if arg.startswith("flip"):
                require(node.get("flip"+arg[-1].upper()) == "1", "flip missing")
            else:
                require(int(node.get("rot")) == (90 if arg == "right" else 270)*60000, "wrong rotation")
    if len(frames) > 1 and "position" not in actions:
        modes = [arg for cmd, arg in goal if cmd == "arrange"]
        for axis, modes_for_axis in [("H", {"left", "right", "center", "space-h"}),
                                     ("V", {"top", "bottom", "middle", "space-v"})]:
            if not modes_for_axis.intersection(modes):
                require(coords(before, axis, after) == coords(after, axis), "unrequested movement")
