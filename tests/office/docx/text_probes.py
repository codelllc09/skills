"""Character effects require explicit checks beyond base WordprocessingML schemas."""
from probes import DOC, W, check_props, glyphs, plain, require

W14 = "{http://schemas.microsoft.com/office/word/2010/wordml}"


def examples(add):
    for n, mode in [(39, "drop"), (40, "margin")]:
        add(n, "native drop-cap", [1, mode, "--expect", "Alpha"], "drop-cap", n)
    for n, mode, marks, paragraph in [
            (8, "drop", ["--before", 0, "--after", 0], ["--align", "center"]),
            (10, "drop", ["--before", 0, "--after", 24], ["--align", "justify", "--left-pt", 36]),
            (12, "margin", ["--before", 24], ["--align", "right", "--line", 2])]:
        add(n, "review paragraph → review paragraph → native drop-cap",
            [[1, "--through", 3, *marks], [1, *paragraph], [1, mode, "--expect", "Alpha"]], "drop-cap", n,
            track="compositional")

    def record(n, flags, **expected):
        add(n, "review format", [1, "Target", *flags.split()], "effects", expected)

    for i, angle in enumerate((135, 45, 0, 90), 73):
        record(i, f"--gradient FF0000 000000 {angle}", angle=angle)
    record(79, "--outline-color 0000FF", color="0000FF")
    record(80, "--outline-color FFFF00", color="FFFF00")
    record(81, "--outline-dash dash", dash="dash")
    record(82, "--outline-dash round-dot", dash="sysDot")
    for n, width in enumerate((1, 2, 3), 83):
        record(n, f"--outline-pt {width}", width=width)
    for n, (depth, gap) in enumerate([("tight", 0), ("full", 0), ("half", 4), ("tight", 8), ("full", 8)], 86):
        record(n, f"--reflection {depth} --reflection-gap {gap}", reflection=(depth, gap))
    tasks = [
        (['--bold', '--italic', '--underline', 'double', '--underline-color', 'FF0000', '--strike',
          '--script', 'subscript', '--border', '--font', 'Arial', '--size', 32, '--color', 'FF0000',
          '--highlight', 'yellow', '--outline-color', '0000FF', '--outline-pt', 2, '--reflection', 'tight'],
         dict(color="0000FF", width=2, reflection=("tight", 0),
              base={"b": True, "i": True, "u": "double", "u@color": "FF0000", "strike": True,
                    "vertAlign": "subscript", "bdr": "single", "rFonts@ascii": "Arial",
                    "sz": "64", "color": "FF0000", "highlight": "yellow"})),
        (['--bold', '--italic', '--underline', 'single', '--underline-color', 'FFFF00', '--strike',
          '--script', 'superscript', '--fill', 'FFFFFF', '--pattern', 'pct15', '--font', 'Comic Sans MS',
          '--size', 40, '--highlight', 'blue', '--outline-dash', 'dash', '--outline-pt', 1,
          '--gradient', 'FF0000', '000000', 0],
         dict(dash="dash", width=1, angle=0,
              base={"b": True, "i": True, "u": "single", "u@color": "FFFF00", "strike": True,
                    "vertAlign": "superscript", "shd": "pct15", "rFonts@ascii": "Comic Sans MS",
                    "sz": "80", "highlight": "blue"})),
        (['--italic', '--no-strike', '--script', 'baseline', '--no-border', '--size', 28, '--highlight', 'yellow',
          '--outline-color', '0000FF', '--outline-dash', 'round-dot', '--outline-pt', 1],
         dict(dash="sysDot", width=1, color="0000FF",
              base={"i": True, "strike": False, "vertAlign": "baseline", "bdr": "none",
                    "sz": "56", "highlight": "yellow"}))]
    for n, (flags, expected) in enumerate(tasks, 1):
        add(n, "review format", [1, "Target", *flags], "effects", expected, track="compositional")
    add(4, "review replace → review format",
        [[1, "Target", "TARGET", "--plain"],
         [1, "TARGET", "--no-bold", "--no-italic", "--underline", "dash", "--border", "--fill", "none",
          "--font", "Arial", "--size", 48, "--color", "FF0000", "--outline-pt", 3, "--reflection", "half",
          "--reflection-gap", 4]], "effects",
        dict(width=3, reflection=("half", 4), upper=True,
             base={"b": False, "i": False, "u": "dash", "bdr": "single", "shd@fill": "auto",
                   "rFonts@ascii": "Arial", "sz": "96", "color": "FF0000"}), track="compositional")


def check_initial(before, after, changed, n):
    old = before.findall(W+"body/"+W+"p")
    first, *rest = after.findall(W+"body/"+W+"p")
    require(changed == {DOC} and plain(before) == plain(after) and plain(first) == "A", "altered content")
    require(len(old) == len(rest) and plain(rest[0]) == plain(old[0])[1:], "misplaced initial")
    check_props(first.find(W+"pPr"), {"framePr@dropCap": "margin" if n in (40, 12) else "drop",
                                       "framePr@lines": "3", "framePr@hSpace": "0"})
    require(int(first.find(W+"r/"+W+"rPr/"+W+"sz").get(W+"val")) >
            int(old[0].find(W+"r/"+W+"rPr/"+W+"sz").get(W+"val")), "initial not enlarged")
    for i, (p, prev) in enumerate(zip(rest, old)):
        require(glyphs(p) == (glyphs(prev)[1:] if i == 0 else glyphs(prev)), "body runs changed")
        if n in (8, 10, 12):
            props = {"spacing@before": "480"} if n == 12 else {"spacing@before": "0",
                                                               "spacing@after": "480" if n == 10 else "0"}
            if not i:
                props.update({8: {"jc": "center"}, 10: {"jc": "both", "ind@left": "720"},
                              12: {"jc": "right", "spacing@line": "480"}}[n])
            check_props(p.find(W+"pPr"), props)


def check(before, after, changed, exp):
    old, = before.iter(W+"p")
    new, = after.iter(W+"p")
    target = "TARGET" if exp.get("upper") else "Target"
    require(changed == {DOC} and plain(new) == plain(old).replace("Target", target), "content changed")
    pos = plain(old).index("Target")
    left, right = glyphs(old), glyphs(new)
    require(left[:pos]+left[pos+6:] == right[:pos]+right[pos+6:], "neighbor changed")
    run, = [r for r in new.iter(W+"r") if plain(r) == target]
    props = run.find(W+"rPr")
    check_props(props, exp.get("base", {}))
    if "angle" in exp:
        grad = props.find(W14+"textFill/"+W14+"gradFill")
        require(int(grad.find(W14+"lin").get(W14+"ang")) == exp["angle"]*60000, "wrong gradient direction")
        require([(n.get(W14+"pos"), n[0].get(W14+"val")) for n in grad.iter(W14+"gs")] ==
                [("0", "FF0000"), ("100000", "000000")], "wrong gradient stops")
    line = props.find(W14+"textOutline")
    if "color" in exp:
        require(line.find(W14+"solidFill/"+W14+"srgbClr").get(W14+"val") == exp["color"], "wrong outline")
    if "width" in exp:
        require(int(line.get(W14+"w")) == exp["width"]*12700 and line.find(W14+"solidFill") is not None,
                "outline width or fill differs")
    if "dash" in exp:
        require(line.find(W14+"prstDash").get(W14+"val") == exp["dash"] and
                (line.get(W14+"cap") == "rnd") == (exp["dash"] == "sysDot"), "wrong outline pattern")
    if "reflection" in exp:
        depth, gap = exp["reflection"]
        node = props.find(W14+"reflection")
        require(int(node.get(W14+"dist")) == gap*12700 and node.get(W14+"sy") == "-100000", "wrong offset")
        extent = int(node.get(W14+"endPos"))
        require(("tight" if extent < 35000 else "full" if extent > 76000 else "half") == depth,
                "wrong reflection depth")
