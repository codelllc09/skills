"""Non-destructive picture cropping, sizing and positioning of existing Word drawings."""
import argparse
import json
import math
from pathlib import Path
import re
from zipfile import BadZipFile, ZipFile

from docx.image.exceptions import UnrecognizedImageError
from docx.image.image import Image
from lxml import etree as ET

from drawing_layout import A, WP, arrange, layout, transform, wrap_kind
import drawing_style
from formatting import field_paragraphs
from native import Parts
from package_io import RID, save, target
from review import MAIN, W
from sections import require_untracked, settings

PIC = "{http://schemas.openxmlformats.org/drawingml/2006/picture}"
WPS = "{http://schemas.microsoft.com/office/word/2010/wordprocessingShape}"
MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
V = "{urn:schemas-microsoft-com:vml}"
GUARDED = {W+t for t in ("ins", "del", "moveFrom", "moveTo", "sdt", "fldSimple", "hyperlink", "txbxContent")}
POINT = 12700


def dimensions(node):
    pair = tuple(int(node.get(k, "")) for k in ("cx", "cy"))
    if min(pair) <= 0:
        raise ValueError("expected positive drawing dimensions")
    return pair


def drawing_frames(root):
    for frame in root.iter(WP+"anchor", WP+"inline"):
        if next(frame.iterancestors(MC+"Fallback"), None) is not None:
            continue
        if frame.getparent().tag == W+"drawing":
            yield frame


class Drawing:
    def __init__(self, parts, frame, protected):
        self.parts = parts
        self.frame = frame
        self.paragraph = next(frame.iterancestors(W+"p"), None)
        self.description = frame.find(WP+"docPr")
        extent = frame.find(WP+"extent")
        if self.description is None or extent is None:
            raise ValueError("drawing lacks dimensions or identification")
        self.width, self.height = dimensions(extent)
        self.pic = frame.find(A+"graphic/"+A+"graphicData/"+PIC+"pic")
        self.shape = frame.find(A+"graphic/"+A+"graphicData/"+WPS+"wsp")
        self.kind = "picture" if self.pic is not None else "shape" if self.shape is not None else "other"
        self.props = (self.pic.find(PIC+"spPr") if self.pic is not None else
                      self.shape.find(WPS+"spPr") if self.shape is not None else None)
        self.xfrm = self.props.find(A+"xfrm") if self.props is not None else None
        self.vml = None
        self.editable = (self.paragraph is not None and self.paragraph not in protected and
                         self.paragraph.getparent().tag == W+"body" and self.props is not None and
                         frame.get("locked") not in ("1", "true") and
                         next(frame.iterancestors(*GUARDED), None) is None)
        alt = next(frame.iterancestors(MC+"AlternateContent"), None)
        if alt is not None:
            fallback = alt.find(MC+"Fallback")
            candidates = [] if fallback is None else list(fallback.iter(V+"shape", V+"rect", V+"oval"))
            if (len(alt.findall(MC+"Choice")) != 1 or len(candidates) != 1
                    or len(list(drawing_frames(alt))) != 1 or self.shape is None):
                self.editable = False
            else:
                self.vml = candidates[0]

    def info(self):
        geom = self.props.find(A+"prstGeom") if self.props is not None else None
        data = dict(name=self.description.get("name"), id=self.description.get("id"), kind=self.kind,
                    alt=self.description.get("descr"), editable=self.editable, wrap=wrap_kind(self.frame),
                    geometry=geom.get("prst") if geom is not None else None, fallback=self.vml is not None,
                    points=[round(v/POINT, 3) for v in (self.width, self.height)])
        if self.pic is not None:
            src = self.pic.find(PIC+"blipFill/"+A+"srcRect")
            data["crop"] = dict(src.attrib) if src is not None else {}
            blip = self.pic.find(PIC+"blipFill/"+A+"blip")
            if blip is not None:
                colors = [{ET.QName(e).localname: dict(e.attrib)} for e in blip
                          if e.tag in (A+"lum", A+"biLevel", A+"grayscl")]
                if colors:
                    data["picture_color"] = colors
        elif self.shape is not None and self.shape.find(WPS+"txbx") is not None:
            body = self.shape.find(WPS+"bodyPr")
            if body is not None:
                data["text_direction"] = body.get("vert", "horz")
                data["text_position"] = body.get("anchor", "t")
        if self.props is not None:
            effects = self.props.find(A+"effectLst")
            if effects is not None:
                data["effects"] = {ET.QName(n).localname: dict(n.attrib) for n in effects if isinstance(n.tag, str)}
            for name, path in (("camera", A+"scene3d/"+A+"camera"), ("bevel", A+"sp3d/"+A+"bevelT")):
                node = self.props.find(path)
                if node is not None:
                    data[name] = node.get("prst")
            for key, location in (("fill", self.props), ("outline", self.props.find(A+"ln"))):
                if location is not None:
                    fill = location.find(A+"solidFill")
                    if fill is not None and len(fill) == 1:
                        data[key] = fill[0].get("val")
                    if location.find(A+"noFill") is not None:
                        data[key] = "none"
                    if key == "outline" and location.get("w"):
                        data["outline_pt"] = round(int(location.get("w"))/POINT, 3)
        if self.xfrm is not None:
            data["rotation"] = int(self.xfrm.get("rot", "0"))/60000
        for direction in ("H", "V"):
            node = self.frame.find(WP+"position"+direction)
            if node is not None and len(node):
                data[direction] = dict(relative=node.get("relativeFrom"), mode=ET.QName(node[0]).localname,
                                       value=node[0].text)
        return data

    def picture(self):
        if self.pic is None or self.xfrm is None:
            raise ValueError("select a single embedded picture with a transform")
        fill = self.pic.find(PIC+"blipFill")
        blip = fill.find(A+"blip") if fill is not None else None
        if (blip is None or not blip.get(RID+"embed") or blip.get(RID+"link")
                or fill.find(A+"stretch/"+A+"fillRect") is None or fill.find(A+"tile") is not None
                or len(fill.findall(A+"srcRect")) > 1):
            raise ValueError("linked, tiled or ambiguous picture")
        links = [n for n in self.parts.rels if n.get("Id") == blip.get(RID+"embed")]
        if (len(links) != 1 or links[0].get("TargetMode") == "External"
                or links[0].get("Type") != RID[1:-1]+"/image"):
            raise ValueError("invalid embedded picture")
        path = target(MAIN, links[0].get("Target", ""))
        if path not in self.parts.package.namelist():
            raise ValueError("missing media")
        return fill, blip, path

    def size(self, w, h):
        ext = self.xfrm.find(A+"ext")
        if ext is None or dimensions(ext) != (self.width, self.height):
            raise ValueError("inconsistent transform and frame dimensions")
        if min(w, h) < 1 or max(w, h) > 20116800:
            raise ValueError("choose dimensions within 22 inches")
        self.width, self.height = w, h
        for n in (self.frame.find(WP+"extent"), ext):
            n.set("cx", str(w))
            n.set("cy", str(h))


def image_size(item, path):
    """Read pixel dimensions without transcoding the media."""
    with item.parts.package.open(path) as stream:
        image = Image.from_file(stream)
    return image.px_width, image.px_height, image.horz_dpi, image.vert_dpi


def crop(item, args):
    fill, _, path = item.picture()
    geom = item.props.find(A+"prstGeom")
    if geom is not None and geom.get("prst") != "rect":
        raise ValueError("select a rectangular picture")
    w, h = item.width, item.height
    if args.ratio:
        if not re.fullmatch(r"[1-9][0-9]{0,4}:[1-9][0-9]{0,4}", args.ratio):
            raise ValueError("use a positive width:height ratio")
        a, b = map(int, args.ratio.split(":"))
        w, h = min(w, round(h*a/b)), min(h, round(w*b/a))
    if args.width_pt is not None or args.height_pt is not None:
        if args.ratio or not all(v is not None and math.isfinite(v) and v > 0 for v in
                                 (args.width_pt, args.height_pt)):
            raise ValueError("choose a ratio or two positive frame dimensions")
        w, h = round(args.width_pt*POINT), round(args.height_pt*POINT)
    item.size(w, h)
    src = fill.find(A+"srcRect")
    if src is not None:
        fill.remove(src)
    fill.find(A+"stretch/"+A+"fillRect").attrib.clear()
    if args.mode == "uncrop":
        if args.ratio or args.width_pt is not None or args.height_pt is not None:
            raise ValueError("uncrop preserves the frame")
        return
    iw, ih, _, _ = image_size(item, path)
    if iw < 1 or ih < 1:
        raise ValueError("invalid image dimensions")
    # A negative source inset letterboxes the image, a positive one trims it.
    ratio = w*ih/(h*iw)
    dx = dy = 0
    if (ratio < 1) == (args.mode == "fill"):
        dx = round(50000*(1-ratio))
    else:
        dy = round(50000*(1-1/ratio))
    if min(dx, dy) < -1000000 or max(dx, dy) >= 50000:
        raise ValueError("crop is outside the supported range")
    if dx or dy:
        src = ET.Element(A+"srcRect", l=str(dx), r=str(dx), t=str(dy), b=str(dy))
        fill.find(A+"stretch").addprevious(src)


def reset(item, args):
    fill, blip, path = item.picture()
    if args.dpi is not None and not args.original_size:
        raise ValueError("--dpi needs --original-size")
    if args.original_size:
        iw, ih, _, _ = image_size(item, path)
        dpi = args.dpi if args.dpi is not None else 96
        if not 1 <= dpi <= 9600:
            raise ValueError("use 1 to 9600 dpi")
        item.size(round(iw*914400/dpi), round(ih*914400/dpi))
    for node in fill.findall(A+"srcRect"):
        fill.remove(node)
    fill.find(A+"stretch/"+A+"fillRect").attrib.clear()
    for node in list(blip):
        if node.tag != A+"extLst":
            blip.remove(node)
    for name in ("effectLst", "effectDag", "scene3d", "sp3d", "ln"):
        for node in item.props.findall(A+name):
            item.props.remove(node)
    for key in ("flipH", "flipV", "rot"):
        item.xfrm.attrib.pop(key, None)
    for node in item.frame.findall(WP+"effectExtent"):
        for edge in "ltrb":
            node.set(edge, "0")


def choose(items, indexes, name):
    if len(set(indexes)) != len(indexes) or any(i < 1 or i > len(items) for i in indexes):
        raise ValueError("use distinct, one-based drawing indexes")
    selected = [items[i-1] for i in indexes]
    if not all(i.editable for i in selected):
        raise ValueError("drawing is protected, unsupported or ambiguous")
    if name is not None and (len(selected) != 1 or selected[0].description.get("name") != name):
        raise ValueError("drawing name changed")
    return selected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for name in ("list", "crop", "reset", "alt", "position", "wrap", "transform", "arrange", "style", "insert"):
        cmd = commands.add_parser(name)
        cmd.add_argument("source", type=Path)
        if name == "list":
            continue
        cmd.add_argument("output", type=Path)
        if name == "insert":
            import drawing_create
            drawing_create.options(cmd)
            continue
        cmd.add_argument("index", type=int, nargs="+" if name == "arrange" else None)
        if name != "arrange":
            cmd.add_argument("--expect", help="expected Word object name")
        if name == "style":
            drawing_style.options(cmd)
        if name == "crop":
            cmd.add_argument("--mode", choices=("fill", "fit", "uncrop"), default="fill")
            cmd.add_argument("--ratio", help="center crop inside the frame, e.g. 16:9")
            cmd.add_argument("--width-pt", type=float)
            cmd.add_argument("--height-pt", type=float)
        elif name == "reset":
            cmd.add_argument("--original-size", action="store_true")
            cmd.add_argument("--dpi", type=int, help="resolution for original pixel dimensions, default 96")
        elif name == "alt":
            cmd.add_argument("description")
        elif name == "position":
            cmd.add_argument("horizontal", choices=("left", "center", "right"))
            cmd.add_argument("vertical", choices=("top", "center", "bottom"))
            cmd.add_argument("--relative", choices=("page", "margin"), default="margin")
        elif name == "wrap":
            cmd.add_argument("mode", choices=("inline", "front", "behind", "square", "top-bottom", "tight", "through"))
            cmd.add_argument("--outline", help="custom contour as x,y pairs separated by spaces, coordinates 0-21600")
        elif name == "transform":
            cmd.add_argument("operation", choices=("left", "right", "flip-h", "flip-v"))
        elif name == "arrange":
            cmd.add_argument("--mode", required=True, choices=(
                "left", "right", "center", "top", "bottom", "middle", "space-h", "space-v",
                "forward", "backward", "front", "back"))
    args = parser.parse_args()
    with ZipFile(args.source) as z:
        parts = Parts(z)
        protected = set(field_paragraphs(parts.doc))
        items = [Drawing(parts, frame, protected) for frame in drawing_frames(parts.doc)]
        if args.action == "list":
            ps = {p: i for i, p in enumerate(parts.doc.iter(W+"p"), 1)}
            for i, item in enumerate(items, 1):
                print(json.dumps(dict(index=i, paragraph=ps.get(item.paragraph), **item.info()), ensure_ascii=False))
            return
        require_untracked(settings(parts)[1])
        if args.action == "insert":
            frame = drawing_create.insert(parts, args)
            item = Drawing(parts, frame, protected)
            if args.text_direction:
                args.text_position = None
                drawing_style.textbox(item, args)
            selected = [item]
        elif args.action == "arrange":
            selected = choose(items, args.index, None)
            arrange(selected, args.mode)
        else:
            selected = choose(items, [args.index], args.expect)
            item = selected[0]
            if args.action == "crop":
                crop(item, args)
            elif args.action == "style":
                drawing_style.apply(item, args)
            elif args.action == "reset":
                reset(item, args)
            elif args.action == "alt":
                item.description.set("descr", args.description)
                if item.vml is not None:
                    item.vml.set("alt", args.description)
            elif args.action == "transform":
                transform(item, args.operation)
            else:
                layout(item, args)
        save(z, args.output, parts.changes)
        print(json.dumps([item.info() for item in selected], ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, BadZipFile, ET.XMLSyntaxError, OSError, OverflowError, UnrecognizedImageError) as exc:
        raise SystemExit(str(exc) or "unsupported picture") from None
