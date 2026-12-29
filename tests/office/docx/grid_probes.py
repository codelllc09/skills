"""Check rectangular table edits against the original grid and paragraph subtrees."""
from probes import DOC, W, plain, require


def examples(add):
    for n, flags in enumerate([["header"], ["dark"], ["colorful", "--accent", 2], ["plain"], ["grid"]], 492):
        add(n, "native layout", [1, "--preset", *flags], "table-style", n)
    add(46, "native layout → native cells → native layout",
        [[1, "--preset", "header"], [1, 1, 1, 3, 3, "--direction", "up"], [1, "--outside", "double"]],
        "table-style", 46, track="compositional")
    add(81, "native table → native layout", [[1, 2, 2, "--data", "$cells"], [1, "--preset", "header"]],
        "table-style", 81, track="compositional")
    add(132, "native sort", [1, 1, "--header-rows", 1, "--expect-header", "Name"], "grid", 132)
    add(133, "native sort", [1, 2, "--header-rows", 1, "--expect-header", "Score",
                             "--numeric", "--descending"], "grid", 133)
    for n, op in [(288, "delete-column"), (290, "insert-column"), (291, "insert-column"),
                  (292, "delete-table"), (293, "delete-row"), (295, "insert-row"),
                  (296, "insert-row"), (297, "split")]:
        args = [1, op, "--expect", "3x3"]
        if n != 292:
            args.extend(["--at", 2 if n == 297 else 1])
        if n in (291, 296):
            args.append("--after")
        add(n, "native grid", args, "grid", n)
    add(95, "native grid → native grid → native grid → native layout → native layout",
        [[1, "insert-row", "--at", 1, "--after"], [1, "insert-column", "--at", 1, "--after"],
         [1, "split", "--at", 2], [1, "--distribute", "columns"], [2, "--distribute", "rows"]],
        "grid", 95, track="compositional")


def rows(table):
    return [[plain(c) for c in row.findall(W+"tc")] for row in table.findall(W+"tr")]


def widths(table):
    values = [int(e.get(W+"w")) for e in table.iter(W+"gridCol")]
    for row in table.findall(W+"tr"):
        require([int(e.get(W+"w")) for e in row.iter(W+"tcW")] == values, "column and cell widths disagree")
    return values


def heights(table):
    return [int(e.get(W+"val")) for e in table.iter(W+"trHeight")]


def check_style(original, saved, before, after, changed, n):
    from lxml import etree as et
    path = "word/styles.xml"
    require(changed == {DOC, path}, "unexpected table style part change")
    style = et.fromstring(saved.read(path))
    table, = after.findall(W+"body/"+W+"tbl")
    props = table.find(W+"tblPr")
    key = props.find(W+"tblStyle").get(W+"val")
    definition, = [s for s in style.iter(W+"style") if s.get(W+"styleId") == key and s.get(W+"type") == "table"]
    label = {493: "Grid Table 5 Dark - Accent 1", 494: "Grid Table 6 Colorful - Accent 2",
             495: "Plain Table 1", 496: "Table Grid"}.get(n, "Grid Table 4 - Accent 1")
    require(definition.find(W+"name").get(W+"val") == label and props.find(W+"tblLook").get(W+"firstRow") == "1",
            "table style or look differs")
    if n != 496:
        regions = {r.get(W+"type"): r for r in definition.iter(W+"tblStylePr")}
        band = next(regions["band1Horz"].iter(W+"shd"))
        require(band.get(W+"fill") not in (None, "auto", "FFFFFF"), "unshaded row band")
        if n != 495:
            require(band.get(W+"themeFill") == ("accent2" if n == 494 else "accent1"), "wrong accent")
        if n == 493:
            for area in ("firstCol", "firstRow"):
                require(next(regions[area].iter(W+"color")).get(W+"val") == "FFFFFF", "dark table text")
    style.remove(definition)
    require(et.tostring(style) == et.tostring(et.fromstring(original.read(path))), "existing style changed")
    if n == 81:
        require(table.getprevious() is after.find(W+"body/"+W+"p") and
                rows(table) == [["R1C1", "R1C2"], ["R2C1", "R2C2"]], "wrong table or placement")
        table.getparent().remove(table)
        require(et.tostring(before) == et.tostring(after), "surrounding document changed")
        return
    if n == 46:
        require([x.get(W+"val") for x in table.iter(W+"textDirection")] == ["btLr"]*9, "wrong text direction")
        require(len(heights(table)) == 3 and min(heights(table)) > 0, "rotated rows may collapse")
        borders = props.find(W+"tblBorders")
        require(all(borders.find(W+k).get(W+"val") == "double" for k in ("top", "bottom", "left", "right")),
                "outside border differs")
    old = before.find(W+"body/"+W+"tbl")
    require(rows(table) == rows(old) and et.tostring(table.find(W+"tblGrid")) == et.tostring(old.find(W+"tblGrid"))
            and [et.tostring(p) for p in before.iter(W+"p")] == [et.tostring(p) for p in after.iter(W+"p")],
            "table size, data or existing text changed")


def check(before, after, changed, n):
    from lxml import etree as et
    require(changed == {DOC}, "unexpected table part change")
    src, dst = before.find(W+"body"), after.find(W+"body")
    old, = src.findall(W+"tbl")
    tables = dst.findall(W+"tbl")
    require(len(tables) == (0 if n == 292 else 2 if n in (95, 297) else 1), "wrong table count")
    require([et.tostring(e) for e in src[1:]] == [et.tostring(e) for e in dst[-(len(src)-1):]], "body changed")
    if n == 292:
        require(len(dst) == len(src)-1, "unexpected table residue")
        return
    if n in (132, 133):
        expected = ["Name", "Alice", "Bob", "Charlie", "Diana"] if n == 132 else ["Score", "92", "88", "85", "78"]
        require([c[n-132] for c in rows(tables[0])] == expected, "sort order differs")
        require(sorted(et.tostring(r) for r in old) == sorted(et.tostring(r) for r in tables[0]),
                "table or row contents changed")
        return
    w, h, values = widths(old), heights(old), rows(old)
    if n in (95, 290, 291, 288):
        pos = int(n in (95, 291))
        if n == 288:
            w.pop(0)
        else:
            w.insert(pos, w[0])
        for row in values:
            if n == 288:
                row.pop(0)
            else:
                row.insert(pos, "")
    if n == 293:
        values.pop(0)
        h.pop(0)
    if n in (95, 295, 296):
        pos = int(n != 295)
        values.insert(pos, [""]*len(w))
        h.insert(pos, h[0])
    if len(tables) == 1:
        table, = tables
        require(rows(table) == values and widths(table) == w and heights(table) == h,
                "wrong table contents or dimensions")
    else:
        a, b = tables
        require(a.getnext().tag == W+"p" and a.getnext().getnext() is b, "missing paragraph separating tables")
        require(rows(a) == values[:1] and rows(b) == values[1:], "incorrect table split")
        if n == 95:
            require(sum(widths(a)) == sum(w) and max(widths(a))-min(widths(a)) <= 1, "upper distribution")
            require(sum(heights(b)) == sum(h[1:]) and max(heights(b))-min(heights(b)) <= 1, "lower distribution")
        else:
            require(widths(a) == w and heights(b) == h[1:], "split resized rows or columns")
        require(widths(b) == w and heights(a) == h[:1], "other dimensions changed")
