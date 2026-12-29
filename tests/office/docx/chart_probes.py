"""Check chart display edits independently of the embedded spreadsheet."""
from probes import require

C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
PART = "word/charts/chart1.xml"


def examples(add):
    add(226, "chart_format switch", [PART], "chart-edit", [226])
    flags = {
        225: ["--reset-series"],
        315: ["--monochrome", "accent5"],
        317: ["--labels", "center"], 318: ["--labels", "outside-end"],
        319: ["--table", "plain"], 320: ["--table", "keys"],
        321: ["--grid", "major-horizontal"], 322: ["--grid", "major-vertical"],
        323: ["--grid", "minor-horizontal"], 324: ["--grid", "minor-vertical"],
        328: ["--legend", "left"], 329: ["--legend", "right"], 330: ["--legend", "top"],
        331: ["--drop-lines"], 332: ["--high-low-lines"],
        333: ["--title", "Chart Title"], 334: ["--title", "Chart Title", "--overlay"],
        335: ["--trend", "exponential"], 336: ["--trend", "linear"], 337: ["--trend", "moving-average"],
        338: ["--up-down-bars"], 339: ["--outline", "0000FF"], 340: ["--outline", "FFC000"],
        341: ["--outline", "00B050"], 342: ["--outline", "FF0000"],
    }
    def record(n, steps, track):
        params = [PART]
        if any(i in {335, 336, 337, 339, 340, 341, 342} for i in steps):
            params += ["--series", "Series 1"]
        for i in steps:
            params.extend(flags[i])
        add(n, "chart_format edit", params, "chart-edit", steps, track=track)
    for i in flags:
        record(i, [i], "atomic")
    for n, side in [(325, "right"), (326, "top"), (327, "bottom")]:
        params = [PART, "--title", "Chart Title", "--legend", side]
        if n == 326:
            params += ["--labels", "outside-end", "--hide-axis", "left", "--hide-axis", "right"]
        else:
            params += ["--grid", "major-horizontal"]
        add(n, "chart_format edit", params, "chart-edit", [n])
    for n, steps in [(19, [333, 328, 318, 321, 319, 339]), (20, [334, 328, 318, 321, 336]),
                     (21, [333, 329, 317, 315]), (22, [331, 338, 333, 317, 329]), (23, [332, 334, 328, 321])]:
        record(n, steps, "compositional")


def value(node, path):
    element = node.find(C+path.replace("/", "/"+C))
    return element.get("val") if element is not None else None


def check(original, saved, changed, steps):
    from lxml import etree as et
    color_part = "word/charts/colors1.xml"
    expected = {PART, color_part} if 315 in steps else {PART}
    require(changed == expected, "changed document, workbook or other chart parts")
    before, after = [et.fromstring(z.read(PART)).find(C+"chart") for z in (original, saved)]
    plot = after.find(C+"plotArea")
    series = list(plot.iter(C+"ser"))
    prior = list(before.iter(C+"ser"))
    if steps == [226]:
        def points(item, name):
            return [x.text for x in item.find(C+name).iter(C+"v")]
        names = [points(x, "tx")[0] for x in prior]
        labels = points(prior[0], "cat")
        columns = [points(x, "val") for x in prior]
        require(len(series) == len(labels), "category count did not become series count")
        for i, s in enumerate(series):
            require(points(s, "tx") == [labels[i]] and points(s, "cat") == names, "wrong transposed headings")
            require(points(s, "val") == [col[i] for col in columns], "wrong transposed values")
            require([f.text for f in s.iter(C+"f")] == [f"Sheet1!$A${i+2}", "Sheet1!$B$1:$D$1",
                                                       f"Sheet1!$B${i+2}:$D${i+2}"], "wrong live links")
        return
    require(len(prior) == len(series) > 0, "series count changed")
    for old, new in zip(prior, series):
        for node in ("idx", "order", "tx", "cat", "val"):
            require(et.tostring(old.find(C+node)) == et.tostring(new.find(C+node)), "series or data changed")
        if 225 not in steps and 315 not in steps and new.findtext(C+"tx//"+C+"v") != "Series 1":
            require(et.tostring(old) == et.tostring(new), "unrelated series changed")
    axes = [a for a in plot if a.tag in {C+"catAx", C+"valAx"}]
    groups = [e for e in plot if e.tag in (C+"barChart", C+"lineChart")]
    for n in steps:
        if n == 225:
            require(not any(x.find(C+"spPr") is not None for x in series), "series formatting remains")
        elif n == 315:
            theme = et.fromstring(saved.read("word/theme/theme1.xml"))
            require(theme.find(".//"+A+"accent5/"+A+"srgbClr").get("val") == "A02B93", "expected purple accent")
            colors = et.fromstring(saved.read(color_part))
            require(colors.get("meth") == "cycle" and len(colors) == len(series) == 3, "palette size or method")
            brightness = []
            for swatch in colors:
                require(swatch.tag == A+"schemeClr" and swatch.get("val") == "accent5", "non-theme color")
                mod = swatch.find(A+"lumMod")
                off = swatch.find(A+"lumOff")
                brightness.append((int(mod.get("val")) if mod is not None else 100000)
                                  +2*(int(off.get("val")) if off is not None else 0))
            require(brightness[0] < brightness[1] < brightness[2], "series shades out of order")
            for s in series:
                i = int(value(s, "idx"))
                item = s.find(C+"spPr/"+A+"solidFill/"+A+"schemeClr")
                require(item is not None and item.get("val") == "accent5" and
                        [(e.tag, e.get("val")) for e in item] == [(e.tag, e.get("val")) for e in colors[i]],
                        "display and palette disagree")
        elif n in (317, 318):
            for group in groups:
                require(value(group, "dLbls/showVal") == "1" and value(group, "dLbls/dLblPos") ==
                        ("ctr" if n == 317 else "outEnd"), "labels missing on at least one group")
        elif n in (319, 320):
            require(value(plot, "dTable/showKeys") == str(n-319), "wrong table keys")
            for prop in ("showHorzBorder", "showVertBorder", "showOutline"):
                require(value(plot, "dTable/"+prop) == "1", "incomplete data table")
        elif n in range(321, 325):
            kind = "majorGridlines" if n < 323 else "minorGridlines"
            side = "l" if n in (321, 323) else "b"
            matches = [e for e in axes if e.find(C+kind) is not None]
            require(len(matches) == 1 and value(matches[0], "axPos") == side
                    and value(matches[0], "delete") == "0", "wrong axis gridlines")
        elif n in (325, 326, 327):
            heading = after.find(C+"title")
            require(heading is not None and "".join(t.text or "" for t in heading.iter(A+"t")) == "Chart Title"
                    and value(heading, "overlay") == "0" and value(after, "autoTitleDeleted") == "0", "wrong title")
            require(value(after, "legend/legendPos") == "rtb"[n-325]
                    and value(after, "legend/overlay") == "0", "legend not in requested position")
            visible = [value(a, "axPos") for a in axes if value(a, "delete") == "0"]
            require("b" in visible and ("l" in visible) == (n != 326), "wrong visible axes")
            grids = [value(a, "axPos") for a in axes if a.find(C+"majorGridlines") is not None]
            require(grids == ([] if n == 326 else ["l"]), "unexpected gridlines")
            if n == 326:
                require("r" not in visible and all(value(g, "dLbls/showVal") == "1" and
                        value(g, "dLbls/dLblPos") == "outEnd" for g in groups), "outside labels not visible")
            else:
                require(all(value(g, "dLbls/showVal") == "0" for g in groups), "unrequested value labels")
        elif n in (328, 329, 330):
            require(value(after, "legend/legendPos") == "lrt"[n-328] and value(after, "legend/overlay") == "0",
                    "wrong legend")
        elif n in (331, 332, 338):
            path = {331: "dropLines", 332: "hiLowLines", 338: "upDownBars"}[n]
            item = plot.find(C+"lineChart/"+C+path)
            require(item is not None, "line chart element missing")
            if n == 338:
                require(all(item.find(C+t) is not None for t in ("upBars", "downBars")), "incomplete up/down bars")
        elif n in (333, 334):
            title = after.find(C+"title")
            require(title is not None and "".join(x.text or "" for x in title.iter(A+"t")) == "Chart Title"
                    and value(title, "overlay") == str(n-333) and value(after, "autoTitleDeleted") == "0", "wrong title")
        elif n in (335, 336, 337):
            trend, = series[0].findall(C+"trendline")
            require(value(trend, "trendlineType") == ("exp", "linear", "movingAvg")[n-335], "wrong trend")
            require(value(trend, "dispRSqr") == value(trend, "dispEq") == "0", "unrequested annotation")
            if n == 337:
                require(value(trend, "period") == "2", "wrong average window")
        else:
            color = series[0].find(C+"spPr/"+A+"ln/"+A+"solidFill/"+A+"srgbClr")
            require(color is not None and color.get("val") == ("0000FF", "FFC000", "00B050", "FF0000")[n-339],
                    "wrong series outline")
    for axis in axes:
        old, = [node for node in before.find(C+"plotArea") if value(node, "axId") == value(axis, "axId")
                and node.tag == axis.tag]
        for n in steps:
            if n == 326 and value(axis, "axPos") in ("l", "r"):
                axis.find(C+"delete").set("val", value(old, "delete"))
            if n in (321, 322, 323, 324, 325, 327):
                for e in list(axis.findall(C+("minorGridlines" if n in (323, 324) else "majorGridlines"))):
                    axis.remove(e)
        require(et.tostring(old) == et.tostring(axis), "axis changed unexpectedly")
