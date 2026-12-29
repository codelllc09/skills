"""Editable DrawingML effects. Never rasterize or replace media."""
from lxml import etree as ET

from drawing_layout import A, POINT
from drawing_style import color, put
from formatting import units

VIEWS = {"front": "orthographicFront", "above": "perspectiveAbove",
         "oblique-bottom-right": "obliqueBottomRight", "isometric-top-up": "isometricTopUp",
         "isometric-left-down": "isometricLeftDown", "isometric-right-up": "isometricRightUp"}
BEVELS = {"angle": "angle", "cross": "cross", "soft-round": "softRound", "convex": "convex"}
SHADOWS = ("outer-center", "outer-bottom-right", "inner-center", "inner-top-left",
           "perspective-upper-left", "perspective-upper-right", "none")
EFFECTS = ("glow", "glow_pt", "soft_edge_pt", "shadow", "reflection", "reflection_gap")
PICTURE = ("recolor", "brightness", "contrast")
KEYS = EFFECTS + PICTURE + ("bevel", "view")
WASHOUT = {"bright": "70000", "contrast": "-70000"}


def options(cmd):
    cmd.add_argument("--glow", help="RGB or accent1 through accent6")
    cmd.add_argument("--glow-pt", help="radius in points, zero to remove")
    cmd.add_argument("--soft-edge-pt")
    cmd.add_argument("--shadow", choices=SHADOWS)
    cmd.add_argument("--reflection", choices=("tight", "half", "full", "none"))
    cmd.add_argument("--reflection-gap", type=int, choices=(0, 4, 8))
    cmd.add_argument("--bevel", choices=BEVELS)
    cmd.add_argument("--view", choices=VIEWS)
    cmd.add_argument("--recolor", choices=("gray", "monochrome", "washout", "none"))
    cmd.add_argument("--brightness", type=int, help="picture brightness adjustment in percent (-100 to 100)")
    cmd.add_argument("--contrast", type=int, help="picture contrast adjustment in percent (-100 to 100)")


def erase(parent, *names):
    for child in list(parent):
        if child.tag in {A+x for x in names}:
            parent.remove(child)


def shadow(effects, name):
    erase(effects, "innerShdw", "outerShdw", "prstShdw")
    if name == "none":
        return
    inner = name.startswith("inner")
    attrs = dict(blurRad=5*POINT, dist=0 if name.endswith("center") else 3*POINT, dir=2700000)
    if name == "inner-top-left":
        attrs["dir"] = 13500000
    if not inner:
        attrs.update(algn="ctr", rotWithShape=0)
        if name == "outer-center":
            attrs.update(sx=102000, sy=102000)
        if name.startswith("perspective"):
            attrs.update(algn="b", sy=23000, kx=1200000 if name.endswith("left") else -1200000,
                         blurRad=6*POINT, dir=5400000, dist=0)
    node = put(effects, "innerShdw" if inner else "outerShdw", **attrs)
    ET.SubElement(color(node, "000000"), A+"alpha", val="50000" if inner else "40000")


def picture_color(item, args):
    _, blip, _ = item.picture()
    mode = args.recolor
    if mode and next(blip.iter(A+"duotone", A+"clrChange", A+"clrRepl", A+"hsl"), None) is not None:
        raise ValueError("resolve the existing picture color transform first")
    def add(name, **attrs):
        ext = blip.find(A+"extLst")
        node = ET.Element(A+name, attrs)
        blip.insert(blip.index(ext) if ext is not None else len(blip), node)
        return node

    had_filter = blip.find(A+"grayscl") is not None or blip.find(A+"biLevel") is not None
    if mode:
        erase(blip, "biLevel", "grayscl")
    if mode == "gray":
        add("grayscl")
    elif mode == "monochrome":
        add("biLevel", thresh="50000")
    levels = blip.findall(A+"lum")
    correction = args.brightness is not None or args.contrast is not None
    if len(levels) > 1 and (correction or mode == "washout"):
        raise ValueError("multiple luminance effects require review")
    if mode == "washout":
        if correction:
            raise ValueError("washout sets both brightness and contrast")
        erase(blip, "lum")
        add("lum", **WASHOUT)
    elif correction:
        lum = levels[0] if levels else add("lum")
        for key, value in (("bright", args.brightness), ("contrast", args.contrast)):
            if value is None:
                continue
            if not -100 <= value <= 100:
                raise ValueError("use -100 to 100 percent")
            if value:
                lum.set(key, str(value*1000))
            else:
                lum.attrib.pop(key, None)
        if not lum.attrib:
            blip.remove(lum)
    elif mode == "none" and not had_filter and len(levels) == 1 and dict(levels[0].attrib) == WASHOUT:
        blip.remove(levels[0])


def apply(item, args):
    props = item.props
    if any(getattr(args, k) is not None for k in PICTURE):
        picture_color(item, args)
    if args.bevel or args.view:
        scene = put(props, "scene3d")
        camera = scene.find(A+"camera")
        if camera is None:
            camera = ET.Element(A+"camera", prst="orthographicFront")
            scene.insert(0, camera)
        if args.view:
            camera.clear()
            camera.set("prst", VIEWS[args.view])
        if scene.find(A+"lightRig") is None:
            scene.insert(1, ET.Element(A+"lightRig", rig="threePt", dir="t"))
        if args.bevel:
            body = put(props, "sp3d")
            put(body, "bevelT", reset=True, prst=BEVELS[args.bevel], w=6*POINT, h=6*POINT)
    if not any(getattr(args, k) is not None for k in EFFECTS):
        return
    if props.find(A+"effectDag") is not None:
        raise ValueError("cannot combine an effect list with an existing effect graph")
    effects = put(props, "effectLst")
    if args.glow is not None and args.glow_pt is None:
        raise ValueError("specify --glow-pt for a glow")
    if args.glow_pt is not None:
        radius = units(args.glow_pt, POINT, 150)
        if bool(radius) != bool(args.glow):
            raise ValueError("use --glow and a positive radius, or --glow-pt 0 alone")
        erase(effects, "glow")
        if radius:
            node = put(effects, "glow", rad=radius)
            ET.SubElement(color(node, args.glow), A+"alpha", val="60000")
    if args.soft_edge_pt is not None:
        radius = units(args.soft_edge_pt, POINT, 150)
        erase(effects, "softEdge")
        if radius:
            put(effects, "softEdge", rad=radius)
    if args.shadow:
        shadow(effects, args.shadow)
    if args.reflection_gap is not None and args.reflection in (None, "none"):
        raise ValueError("choose a visible reflection with --reflection-gap")
    if args.reflection:
        erase(effects, "reflection")
        if args.reflection != "none":
            end = {"tight": 27500, "half": 55000, "full": 90000}[args.reflection]
            put(effects, "reflection", blurRad=6350, stA=52000, endA=300, endPos=end, dir=5400000,
                dist=(args.reflection_gap or 0)*POINT, fadeDir=5400000, sy=-100000, algn="bl", rotWithShape=0)
    if not len(effects):
        props.remove(effects)
