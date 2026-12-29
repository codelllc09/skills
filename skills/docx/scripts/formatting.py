"""Set only requested WordprocessingML properties on existing runs and paragraphs."""
import argparse
from decimal import Decimal, InvalidOperation
import re

from lxml import etree as ET
from package_io import relpath, target, xml

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
W14 = "{http://schemas.microsoft.com/office/word/2010/wordml}"
MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
MAIN = "word/document.xml"
# Transitional child order. Insert a missing property without reordering existing markup.
ORDER = {
    "rPr": """rStyle rFonts b bCs i iCs caps smallCaps strike dstrike outline shadow emboss imprint
        noProof snapToGrid vanish webHidden color spacing w kern position sz szCs highlight u effect
        bdr shd fitText vertAlign rtl cs em lang eastAsianLayout specVanish oMath rPrChange""",
    "pPr": """pStyle keepNext keepLines pageBreakBefore framePr widowControl numPr suppressLineNumbers
        pBdr shd tabs suppressAutoHyphens kinsoku wordWrap overflowPunct topLinePunct autoSpaceDE
        autoSpaceDN bidi adjustRightInd snapToGrid spacing ind contextualSpacing mirrorIndents
        suppressOverlap jc textDirection textAlignment textboxTightWrap outlineLvl divId cnfStyle
        rPr sectPr pPrChange""",
    "pBdr": "top left bottom right between bar",
    "tblPr": """tblStyle tblpPr tblOverlap bidiVisual tblStyleRowBandSize tblStyleColBandSize tblW jc
        tblCellSpacing tblInd tblBorders shd tblLayout tblCellMar tblLook tblCaption tblDescription tblPrChange""",
    "tblBorders": "top left bottom right insideH insideV",
    "tcPr": "cnfStyle tcW gridSpan hMerge vMerge tcBorders shd noWrap tcMar textDirection tcFitText vAlign hideMark headers cellIns cellDel cellMerge tcPrChange",
    "numPr": "ilvl numId numberingChange ins",
    "footnotePr": "pos numFmt numStart numRestart footnote",
    "endnotePr": "pos numFmt numStart numRestart endnote",
    "sectPr": """headerReference footerReference footnotePr endnotePr type pgSz pgMar paperSrc
        pgBorders lnNumType pgNumType cols formProt vAlign noEndnote titlePg textDirection bidi
        rtlGutter docGrid printerSettings sectPrChange""",
    "settings": """writeProtection view zoom removePersonalInformation removeDateAndTime
        doNotDisplayPageBoundaries displayBackgroundShape printPostScriptOverText printFractionalCharacterWidth
        printFormsData embedTrueTypeFonts embedSystemFonts saveSubsetFonts saveFormsData mirrorMargins
        alignBordersAndEdges bordersDoNotSurroundHeader bordersDoNotSurroundFooter gutterAtTop hideSpellingErrors
        hideGrammaticalErrors activeWritingStyle proofState formsDesign attachedTemplate linkStyles
        stylePaneFormatFilter stylePaneSortMethod documentType mailMerge revisionView trackRevisions
        doNotTrackMoves doNotTrackFormatting documentProtection autoFormatOverride styleLockTheme styleLockQFSet
        defaultTabStop autoHyphenation consecutiveHyphenLimit hyphenationZone doNotHyphenateCaps showEnvelope
        summaryLength clickAndTypeStyle defaultTableStyle evenAndOddHeaders""",
}
RANK = {W+k: {W+n: i for i, n in enumerate(names.split())} for k, names in ORDER.items()}
ALIGN = {"left": "left", "center": "center", "right": "right", "justify": "both"}
UNDERLINES = "single words double thick dotted dash dotDash dotDotDash wave none".split()
HIGHLIGHTS = "black blue cyan green magenta red yellow white darkBlue darkCyan darkGreen darkMagenta darkRed darkYellow darkGray lightGray none".split()


def put(parent, tag, **attrs):
    nodes = parent.findall(W+tag)
    if len(nodes) > 1:
        raise ValueError("ambiguous property "+tag)
    if nodes:
        node = nodes[0]
    else:
        node = ET.Element(W+tag)
        rank = RANK.get(parent.tag)
        index = 0
        if rank:
            index = next((i for i, n in enumerate(parent) if rank.get(n.tag, 999) > rank[node.tag]), len(parent))
        parent.insert(index, node)
    for key, value in attrs.items():
        if value is not None:
            node.set(W+key, str(value))
        else:
            node.attrib.pop(W+key, None)
    return node


def related(package, kind):
    links = [r for r in xml(package, relpath(MAIN)) if r.get("Type", "").endswith("/"+kind)]
    if len(links) != 1 or links[0].get("TargetMode") == "External":
        raise ValueError("missing or ambiguous Word "+kind+" relationship")
    return target(MAIN, links[0].get("Target"))


def field_paragraphs(root):
    """Include intermediate paragraphs in multi-paragraph fields such as a TOC."""
    depth = 0
    for node in root.iter(W+"p", W+"fldChar"):
        if node.tag == W+"fldChar":
            depth += {"begin": 1, "end": -1}.get(node.get(W+"fldCharType"), 0)
        elif depth or next(node.iter(W+"fldChar"), None) is not None:
            yield node


def units(value, multiplier, limit, positive=False):
    try:
        n = Decimal(str(value))
        if not n.is_finite() or n < 0 or n > limit or positive and n == 0:
            raise ValueError("invalid quantity: "+str(value))
        size = n*multiplier
        if size != size.to_integral_value():
            raise ValueError("quantity cannot be expressed in Word units: "+str(value))
        return int(size)
    except InvalidOperation:
        raise ValueError("expected a number: "+str(value)) from None


def rgb(value):
    if not re.fullmatch(r"[a-fA-F0-9]{6}", value):
        raise ValueError("expected a six-digit RGB color")
    return value.upper()


def options(cmd, action):
    if action == "format":
        for flag in ("bold", "italic", "strike", "border"):
            cmd.add_argument("--"+flag, action=argparse.BooleanOptionalAction)
        cmd.add_argument("--clear", action="store_true", help="clear direct character appearance")
        cmd.add_argument("--script", choices=("baseline", "superscript", "subscript"))
        cmd.add_argument("--ligatures", choices=("none", "standard"))
        cmd.add_argument("--outline-color", help="RGB or none")
        cmd.add_argument("--outline-pt", help="character outline width in points")
        cmd.add_argument("--outline-dash", choices=("solid", "dash", "round-dot"))
        cmd.add_argument("--gradient", nargs=3, metavar=("FROM", "TO", "DEGREES"))
        cmd.add_argument("--reflection", choices=("tight", "half", "full", "none"))
        cmd.add_argument("--reflection-gap", type=int, choices=(0, 4, 8))
        cmd.add_argument("--highlight", choices=HIGHLIGHTS)
        cmd.add_argument("--underline", choices=UNDERLINES)
        cmd.add_argument("--pattern", choices=["clear", "solid", "pct5", "pct10", "pct15", "pct20", "pct25", "pct50"])
        for flag in ("font", "east-asia", "color", "size", "underline-color", "fill"):
            cmd.add_argument("--"+flag)
    else:
        cmd.add_argument("--through", type=int, help="last paragraph (inclusive)")
        cmd.add_argument("--body-only", action="store_true", help="only top-level body paragraphs")
        cmd.add_argument("--inherit-size", action="store_true",
                         help="remove direct font sizes on the paragraph mark and plain runs")
        cmd.add_argument("--align", choices=ALIGN)
        line = cmd.add_mutually_exclusive_group()
        line.add_argument("--line", help="line spacing multiple, e.g. 1.5")
        line.add_argument("--line-pt", help="exact line spacing, points")
        first = cmd.add_mutually_exclusive_group()
        first.add_argument("--first-line-chars", help="first line indentation, characters")
        first.add_argument("--hanging-pt", help="hanging indentation, points")
        for flag in ("before", "after", "left-pt", "style", "only-style"):
            cmd.add_argument("--"+flag)
        for flag in ("list-level", "outline-level"):
            cmd.add_argument("--"+flag, type=int, choices=range(1, 10))
        cmd.add_argument("--border", choices=("top", "bottom"))
        for flag in ("keep-next", "page-break-before"):
            cmd.add_argument("--"+flag, action=argparse.BooleanOptionalAction)


def uses_effects(args):
    return any(getattr(args, k) is not None for k in
               ("ligatures", "outline_color", "outline_pt", "outline_dash", "gradient", "reflection", "reflection_gap"))


def has_format(args):
    keys = "bold italic strike script font east_asia size color highlight underline underline_color border fill pattern"
    return args.clear or uses_effects(args) or any(getattr(args, k) is not None for k in keys.split())


def format_run(run, args):
    props = put(run, "rPr")
    if not has_format(args):
        raise ValueError("provide at least one format option")
    if args.clear:
        # Keep language, visibility, proofing and named character styles.
        for node in list(props):
            if node.tag in RANK[W+"rPr"] and node.tag not in {
                W+x for x in ("rStyle", "lang", "rtl", "cs", "noProof", "vanish", "webHidden", "specVanish", "oMath")
            }:
                props.remove(node)
    for key, tag in ((args.bold, "b"), (args.italic, "i"), (args.strike, "strike")):
        if key is not None:
            put(props, tag, val=int(key))
            if tag in ("b", "i") and props.find(W+tag+"Cs") is not None:
                put(props, tag+"Cs", val=int(key))
            if tag == "strike" and props.find(W+"dstrike") is not None:
                props.remove(props.find(W+"dstrike"))
    if args.script:
        put(props, "vertAlign", val=args.script)
    if args.size is not None:
        size = units(args.size, 2, 1638, True)
        if size < 2:
            raise ValueError("font must be at least 1pt")
        put(props, "sz", val=size)
        if props.find(W+"szCs") is not None:
            put(props, "szCs", val=size)
    if args.color is not None:
        put(props, "color", val=rgb(args.color), themeColor=None, themeTint=None, themeShade=None)
    for font, attrs in ((args.font, ("ascii", "hAnsi")), (args.east_asia, ("eastAsia",))):
        if font is None:
            continue
        if not font.strip() or len(font) > 31 or any(c in font for c in "\r\n\t"):
            raise ValueError("invalid font name")
        for attr in attrs:
            put(props, "rFonts", **{attr: font, attr+"Theme": None})
    if args.highlight:
        put(props, "highlight", val=args.highlight)
    if args.underline:
        put(props, "u", val=args.underline)
    if args.underline_color is not None:
        u = props.find(W+"u")
        if u is None or u.get(W+"val") in ("none", None):
            raise ValueError("select an existing underline or specify --underline")
        put(props, "u", color=rgb(args.underline_color), themeColor=None, themeTint=None, themeShade=None)
    if args.border is not None:
        put(props, "bdr", val="single" if args.border else "none", sz=4, space=0,
            color="auto", themeColor=None, themeShade=None, themeTint=None)
    if args.fill is not None:
        if args.fill == "none" and args.pattern:
            raise ValueError("cannot combine a pattern with no fill")
        put(props, "shd", val=args.pattern or "clear", color="auto",
            fill="auto" if args.fill == "none" else rgb(args.fill), themeColor=None,
            themeFill=None, themeTint=None, themeShade=None, themeFillTint=None, themeFillShade=None)
    elif args.pattern:
        raise ValueError("--pattern requires --fill")
    if uses_effects(args) or args.clear or args.color is not None:
        from text_effects import apply
        apply(props, args)
    if not len(props):
        run.remove(props)
    return run


def resolve_style(styles, name):
    matches = []
    for style in styles.findall(W+"style"):
        if style.get(W+"type") != "paragraph":
            continue
        key = style.get(W+"styleId")
        title = style.find(W+"name")
        if key and (key == name or title is not None and title.get(W+"val", "").casefold() == name.casefold()):
            matches.append(key)
    if len(matches) != 1:
        raise ValueError(f"missing or ambiguous paragraph style: {name}")
    return matches[0]


def list_definition(numbering, number):
    instances = [n for n in numbering.findall(W+"num") if n.get(W+"numId") == number]
    if len(instances) != 1 or len(instances[0].findall(W+"abstractNumId")) != 1:
        raise ValueError("missing or ambiguous list")
    key = instances[0].find(W+"abstractNumId").get(W+"val")
    layouts = [n for n in numbering.findall(W+"abstractNum") if n.get(W+"abstractNumId") == key]
    if len(layouts) != 1 or layouts[0].find(W+"numStyleLink") is not None:
        raise ValueError("missing, ambiguous or indirectly linked list definition")
    levels = {int(n.get(W+"ilvl"))+1: n for n in layouts[0].findall(W+"lvl")}
    if len(levels) != len(layouts[0].findall(W+"lvl")) or not set(levels) <= set(range(1, 10)):
        raise ValueError("invalid list level definitions")
    overrides = set()
    for sub in instances[0].findall(W+"lvlOverride"):
        index = int(sub.get(W+"ilvl"))+1
        replacement = sub.findall(W+"lvl")
        if index in overrides or index not in levels or len(replacement) > 1:
            raise ValueError("invalid list override")
        overrides.add(index)
        if replacement:
            if replacement[0].get(W+"ilvl") != str(index-1):
                raise ValueError("inconsistent list override")
            levels[index] = replacement[0]
    return instances[0], levels


def set_level(props, numbering, level):
    number = props.find(W+"numPr/"+W+"numId")
    if number is None or number.get(W+"val") in (None, "0"):
        raise ValueError("expected a directly numbered paragraph")
    if level not in list_definition(numbering, number.get(W+"val"))[1]:
        raise ValueError("requested level does not exist in this list definition")
    put(put(props, "numPr"), "ilvl", val=level-1)


def inherit_size(p):
    if next(p.iter(W+"ins", W+"del", W+"moveFrom", W+"moveTo", W+"rPrChange"), None) is not None:
        raise ValueError("resolve run revisions before resetting font sizes")
    for node in p.findall(W+"pPr")+p.findall(W+"r"):
        if node.tag == W+"r" and any(c.tag not in {W+"rPr", W+"t", W+"tab", W+"br"} for c in node):
            continue
        props = node.find(W+"rPr")
        if props is not None:
            for size in props.findall(W+"sz")+props.findall(W+"szCs"):
                props.remove(size)
            if not len(props) and not props.attrib:
                node.remove(props)


def paragraphs(package, root, args):
    start = args.paragraph
    end = args.through if args.through is not None else start
    if start < 1 or end < start:
        raise ValueError("choose a positive increasing paragraph range")
    if not args.inherit_size and not any(getattr(args, k) is not None for k in (
            "align line line_pt before after left_pt first_line_chars hanging_pt style list_level "
            "outline_level border keep_next page_break_before").split()):
        raise ValueError("provide at least one paragraph format option")
    style = only = default = None
    if args.style is not None or args.only_style is not None:
        styles = xml(package, related(package, "styles"))
        if args.style is not None:
            style = resolve_style(styles, args.style)
        if args.only_style is not None:
            only = resolve_style(styles, args.only_style)
            defaults = [n.get(W+"styleId") for n in styles.findall(W+"style")
                        if n.get(W+"type") == "paragraph" and n.get(W+"default") in ("1", "true", "on")]
            default = defaults[0] if len(defaults) == 1 else None
    numbering = xml(package, related(package, "numbering")) if args.list_level else None
    changed = []
    fields = set(field_paragraphs(root))
    last = 0
    for index, p in enumerate(root.iter(W+"p"), 1):
        if index > end:
            break
        if index < start:
            continue
        last = index
        prev = p.find(W+"pPr/"+W+"pStyle")
        if only and (prev.get(W+"val") if prev is not None else default) != only:
            continue
        if args.body_only and p.getparent().tag != W+"body":
            continue
        if next(p.iterancestors(MC+"AlternateContent"), None) is not None:
            raise ValueError(f"paragraph {index} belongs to alternate content; select ordinary body prose")
        if (p in fields or p.find(W+"pPr/"+W+"pPrChange") is not None
                or next(p.iterancestors(*(W+t for t in ("sdt", "fldSimple", "ins", "del", "moveFrom", "moveTo"))),
                        None) is not None):
            raise ValueError(f"paragraph {index} is inside a control, field or revision")
        props = put(p, "pPr")
        if style:
            put(props, "pStyle", val=style)
        if args.inherit_size:
            inherit_size(p)
        if args.align:
            put(props, "jc", val=ALIGN[args.align])
        if args.line is not None:
            put(props, "spacing", lineRule="auto", line=units(args.line, 240, 100, True))
        if args.line_pt is not None:
            put(props, "spacing", lineRule="exact", line=units(args.line_pt, 20, 1584, True))
        for side, value in (("before", args.before), ("after", args.after)):
            if value is not None:
                put(props, "spacing", **{side: units(value, 20, 1584), side+"Lines": None, side+"Autospacing": 0})
        if args.left_pt is not None:
            put(props, "ind", left=units(args.left_pt, 20, 1584), leftChars=None, start=None, startChars=None)
        if args.first_line_chars is not None:
            put(props, "ind", firstLineChars=units(args.first_line_chars, 100, 100), firstLine=None,
                hanging=None, hangingChars=None)
        if args.hanging_pt is not None:
            put(props, "ind", hanging=units(args.hanging_pt, 20, 1584), hangingChars=None,
                firstLine=None, firstLineChars=None)
        if args.border:
            put(put(props, "pBdr"), args.border, val="single", sz=4, space=1, color="auto",
                themeColor=None, themeTint=None, themeShade=None)
        if args.list_level:
            set_level(props, numbering, args.list_level)
        if args.outline_level:
            put(props, "outlineLvl", val=args.outline_level-1)
        for key, value in (("keepNext", args.keep_next), ("pageBreakBefore", args.page_break_before)):
            if value is not None:
                put(props, key, val=int(value))
        changed.append(index)
    if last != end or not changed:
        raise ValueError("paragraph range out of bounds or no matching paragraphs")
    return changed
