"""Check media, geometry, content and rendering attributes independently."""
from drawing_probes import A, WP, V, frame_nodes
from probes import DOC, W, plain, require

WPS = "{http://schemas.microsoft.com/office/word/2010/wordprocessingShape}"


def examples(add):
    def one(n, flags, **expected):
        add(n, "drawings style", [1, *flags.split()], "appearance", expected)

    for n, direction in [(299, "down"), (500, "horizontal"), (501, "down"), (502, "up"), (503, "east-asian")]:
        one(n, "--text-direction "+direction, vert={"down": "vert", "up": "vert270",
                                                    "horizontal": "horz", "east-asian": "eaVert"}[direction])
    for n, (setting, pos) in enumerate([("bottom", "b"), ("middle", "ctr"), ("top", "t")], 497):
        one(n, "--text-position "+setting, anchor=pos)
    for i, color in enumerate(("0070C0", "00B050", "EE0000")):
        one(429+i, "--outline "+color, outline=color)
        one(475+i, "--outline "+color, outline=color)
    for i, color in enumerate(("0070C0", "EE0000")):
        one(473+i, "--fill "+color, fill=color)
    for n, label, result in [(470, "callout", "borderCallout1"), (471, "oval", "ellipse"),
                             (472, "bolt", "lightningBolt")]:
        one(n, "--geometry "+label, shape=result)
    for n, c, points in [(415, "4472C4", 8), (416, "FF0000", 8), (423, "accent4", 11),
                         (424, "accent6", 18), (441, "accent4", 11), (442, "accent6", 18)]:
        one(n, f"--glow {c} --glow-pt {points}", glow=(c, points))
    for n, shadow in [(425, "outer-center"), (426, "outer-bottom-right"), (443, "inner-center"),
                      (444, "inner-top-left"), (445, "outer-center"), (446, "outer-bottom-right"),
                      (447, "perspective-upper-left"), (448, "perspective-upper-right")]:
        one(n, "--shadow "+shadow, shadow=shadow)
    for n, points in [(427, 25), (428, 50), (449, 25), (450, 50)]:
        one(n, f"--soft-edge-pt {points}", soft=points)
    for n, name, elem in [(451, "monochrome", "biLevel"), (452, "gray", "grayscl"), (453, "washout", "lum")]:
        one(n, "--recolor "+name, recolor=elem)
    for n, depth, gap in [(454, "full", 0), (455, "half", 4), (456, "half", 0), (457, "tight", 0),
                          (465, "full", 0), (466, "half", 0), (467, "tight", 4), (468, "tight", 8), (469, "tight", 0)]:
        one(n, f"--reflection {depth} --reflection-gap {gap}", reflection=(depth, gap))
    for n, preset, view in [(458, "isometric-top-up", "isometricTopUp"),
                            (459, "oblique-bottom-right", "obliqueBottomRight"), (460, "above", "perspectiveAbove"),
                            (515, "isometric-left-down", "isometricLeftDown"),
                            (516, "isometric-right-up", "isometricRightUp"), (517, "above", "perspectiveAbove")]:
        one(n, "--view "+preset, camera=view)
    for n, kind in [(302, "angle"), (303, "cross"), (304, "soft-round"), (512, "angle"),
                    (513, "convex"), (514, "soft-round")]:
        one(n, "--bevel "+kind, bevel="softRound" if kind == "soft-round" else kind)

    def multi(n, flags, **exp):
        params = [1, *flags.split()]
        if "crop" in exp:
            entry, params = "drawings crop → drawings style", [[1, "--ratio", exp["crop"]], params]
        else:
            entry = "drawings style"
        add(n, entry, params, "appearance", exp, track="compositional")

    multi(32, "--shadow outer-center", crop="16:9", shadow="outer-center")
    multi(33, "--reflection tight", crop="1:1", reflection=("tight", 0))
    effects = "--shadow outer-center --glow accent4 --glow-pt 11 --reflection tight"
    shared = dict(shadow="outer-center", glow=("accent4", 11), reflection=("tight", 0))
    multi(34, effects, **shared)
    multi(35, "--shadow outer-center --soft-edge-pt 25 --recolor gray",
          shadow="outer-center", soft=25, recolor="grayscl")
    multi(38, "--fill EE0000 --outline 0070C0 "+effects, fill="EE0000", outline="0070C0", **shared)
    multi(39, "--fill 0070C0 --outline 00B050 --shadow outer-center --soft-edge-pt 25",
          fill="0070C0", outline="00B050", shadow="outer-center", soft=25)
    multi(37, "--geometry oval --bevel angle --fill EE0000 --outline 0070C0 "+effects,
          shape="ellipse", bevel="angle", fill="EE0000", outline="0070C0", **shared)
    multi(40, "--geometry bolt --bevel cross --fill 0070C0 --outline 00B050 --soft-edge-pt 25",
          shape="lightningBolt", bevel="cross", fill="0070C0", outline="00B050", soft=25)

    def create(n, kind, shape, size, more=(), flags=None, **exp):
        inputs = [2 if flags else 1, kind, "--name", "Example", "--x-pt", 100, "--y-pt", 100,
                  "--width-pt", size[0], "--height-pt", size[1], *more]
        expected = dict(created=size, shape=shape, **exp)
        if flags:
            add(n, "drawings insert → drawings style", [inputs, [1, *flags.split()]], "appearance",
                expected, track="compositional")
        else:
            add(n, "drawings insert", inputs, "appearance", expected)
    for n, (key, shape) in enumerate([("burst", "irregularSeal1"), ("rectangle", "rect"),
                                     ("arrow", "rightArrow"), ("star8", "star8")], 157):
        create(n, key, shape, (100, 80))
    create(206, "textbox", "rect", (200, 80), text="")
    create(211, "textbox", "rect", (80, 200), ["--text-direction", "east-asian"], text="", vert="eaVert")
    for n, mode, options in [(72, "--bevel angle", {"bevel": "angle"}), (73, "--fill FF0000", {"fill": "FF0000"}),
                             (74, "--glow accent4 --glow-pt 11", {"glow": ("accent4", 11)}),
                             (75, "--shadow outer-center", {"shadow": "outer-center"})]:
        create(n, "rectangle", "rect", (100, 80), flags=mode, **options)
    create(83, "textbox", "rect", (200, 80), ["--text", "Sample Text"], "--text-direction down",
           text="Sample Text", vert="vert")
    create(84, "textbox", "rect", (200, 80), ["--text", "Sample Text"], "--outline 0070C0",
           text="Sample Text", outline="0070C0")


def created(before, after, frame, exp):
    from copy import deepcopy
    from lxml import etree as et
    from drawing_probes import size
    require(frame.tag == WP+"anchor" and size(frame) == tuple(12700*v for v in exp["created"]),
            "size or anchor differs")
    for axis in ("H", "V"):
        pos = frame.find(WP+"position"+axis)
        require(pos.get("relativeFrom") == "page" and int(pos[0].text) == 1270000, "wrong page position")
    if "text" in exp:
        require([plain(p) for p in after.iter(W+"txbxContent")] == [exp["text"]]*2, "text box copies differ")
        require(next(frame.iter(WPS+"cNvSpPr")).get("txBox") == "1", "not a text box")
        require(next(frame.iter(WPS+"bodyPr")).get("vert") == exp.get("vert", "horz"), "wrong writing direction")
    clean = deepcopy(after)
    run, = [n.getparent() for n in clean.iter("{*}AlternateContent")]
    require(run.getparent() is clean.find(W+"body").findall(W+"p")[-1], "wrong anchor paragraph")
    run.getparent().remove(run)
    require(et.tostring(clean) == et.tostring(before), "existing document changed")


def check(z, before, after, changed, exp):
    from lxml import etree as et
    require(changed == {DOC}, "media or relationships changed")
    frame, = frame_nodes(after)
    if "created" in exp:
        created(before, after, frame, exp)
    else:
        require(plain(before) == plain(after), "body text changed")
        src, = frame_nodes(before)
    if "crop" in exp:
        from drawing_probes import picture
        picture(z, src, frame, exp["crop"])
    for prop in (WP+"docPr", WP+"extent", WP+"positionH", WP+"positionV", ".//"+A+"xfrm"):
        if "created" in exp:
            break
        if "crop" in exp and prop in (WP+"extent", ".//"+A+"xfrm"):
            continue
        old, new = src.find(prop), frame.find(prop)
        require((old is None and new is None) or et.tostring(old) == et.tostring(new), "frame moved or resized")
    props, = frame.iter("{*}spPr")
    if "shape" in exp:
        require(props.find(A+"prstGeom").get("prst") == exp["shape"], "preset geometry differs")
    if "created" not in exp and ("vert" in exp or "anchor" in exp):
        body, = frame.iter(WPS+"bodyPr")
        old, = src.iter(WPS+"bodyPr")
        require(dict(body.attrib) == {**old.attrib, **exp}, "unexpected text box changes")
        require([et.tostring(p) for p in before.iter(W+"txbxContent")] ==
                [et.tostring(p) for p in after.iter(W+"txbxContent")], "changed text box content")
        box, = after.iter(V+"textbox")
        if exp.get("vert") == "horz":
            require("layout-flow:vertical" not in box.get("style", ""), "vertical fallback remains")
        if "anchor" in exp:
            legacy = {"b": "bottom", "ctr": "middle", "t": "top"}[exp["anchor"]]
            require("v-text-anchor:"+legacy in box.getparent().get("style"), "fallback alignment differs")
    for key, tag in (("outline", "strokecolor"), ("fill", "fillcolor")):
        if key in exp:
            parent = props if key == "fill" else props.find(A+"ln")
            require(parent.find(A+"solidFill/"+A+"srgbClr").get("val") == exp[key], "wrong "+key)
            for v in after.iter(V+"shape", V+"rect", V+"oval"):
                require(v.get(tag, "").upper() == "#"+exp[key], "stale fallback color")
    for prop, tag in (("camera", "camera"), ("bevel", "bevelT")):
        if prop in exp:
            require(next(props.iter(A+tag)).get("prst") == exp[prop], "wrong 3D preset")
    if "recolor" in exp:
        node, = frame.iter(A+exp["recolor"])
        require(node.getparent().tag == A+"blip", "recolor must remain editable")
        if exp["recolor"] == "biLevel":
            require(node.get("thresh") == "50000", "monochrome threshold differs")
        if exp["recolor"] == "lum":
            require(int(node.get("bright")) > 0 > int(node.get("contrast")), "not washed out")
    if "glow" in exp:
        key, radius = exp["glow"]
        glow, = props.iter(A+"glow")
        require(glow[0].get("val") == key and int(glow.get("rad")) == 12700*radius, "wrong glow")
        require((glow[0].tag == A+"schemeClr") == key.startswith("accent"), "theme link differs")
    if "soft" in exp:
        require(int(next(props.iter(A+"softEdge")).get("rad")) == 12700*exp["soft"], "wrong soft edges")
    if "reflection" in exp:
        depth, gap = exp["reflection"]
        node, = props.iter(A+"reflection")
        end = int(node.get("endPos"))
        require(int(node.get("dist")) == gap*12700 and int(node.get("sy")) < 0 and
                ("tight" if end < 35000 else "full" if end > 76000 else "half") == depth, "wrong reflection")
    if "shadow" in exp:
        name = exp["shadow"]
        node, = props.iter(A+"innerShdw", A+"outerShdw")
        require((node.tag == A+"innerShdw") == name.startswith("inner"), "wrong shadow type")
        if name.startswith("perspective"):
            require(0 < int(node.get("sy")) < 100000 and
                    (int(node.get("kx")) > 0) == name.endswith("left"), "wrong perspective")
        elif name.endswith("center"):
            require(int(node.get("dist", "0")) == 0, "not a centered shadow")
        else:
            require(int(node.get("dist")) > 0 and int(node.get("dir")) ==
                    (13500000 if name.endswith("top-left") else 2700000), "shadow direction differs")
