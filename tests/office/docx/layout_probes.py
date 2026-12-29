"""Layout exercises with independently checked anchors, neighboring content and fields."""
from probes import DOC, REL, R, W, plain, require


def examples(add):
    add(109, "word_refresh --index", [], "desktop", None)
    cite = ["Smith2020", "--before", 1]
    add(101, "citations add", ["--paragraph", 1, "--match", "TARGET"], "layout-edit", ("bibliography", None))
    for n, title in enumerate(("Bibliography", "References", "Works Cited"), 134):
        add(n, "citations add", ["--title", title, "--before", 1], "layout-edit", ("bibliography", title))
    for n, style in ((137, "APA"), (138, "IEEE"), (139, "MLA")):
        add(n, "citations style", [style], "layout-edit", ("citation-style", style))
    add(140, "citations cite", cite, "layout-edit", ("citation", "Smith2020"))
    add(17, "native note → native note → sections story → sections story → citations cite → citations add",
        [[1, "TARGET", "This is a footnote."], [1, "TARGET", "This is an endnote.", "--kind", "endnote"],
         [1, "header", "--text", "{PAGE}", "--align", "left"], [1, "footer", "--text", "{PAGE}", "--align", "left"],
         cite, ["--title", "Bibliography"]], "layout-edit", ("compound", "Smith2020"), track="compositional")
    for n, token in enumerate(("AUTHOR", "TITLE", "FILENAME"), 98):
        add(n, "sections story", [1, "header", "--text", "{"+token+"}"], "layout-edit", ("property", token))
    for n, count in ((102, 2), (110, 1)):
        add(n, "sections break", [1, "TARGET", *(["--blank"] if count == 2 else [])], "layout-edit", ("break", count))
    for n, part in ((106, "footer"), (107, "header")):
        add(n, "sections story", [1, part, "--clear"], "layout-edit", ("clear", part))
    add(108, "sections rule", [1, "TARGET"], "layout-edit", ("rule", None))
    for n, part in ((149, "footer"), (161, "header")):
        add(n, "sections story", [1, part, "--blank-three", "[Type here]"], "layout-edit", ("zones", part))
    add(111, "contents remove", [], "layout-edit", ("remove", None))
    for n, title in [(203, "Contents"), (204, "Table of Contents")]:
        add(n, "contents add", [1, "--title", title], "layout-edit", ("toc", title))
    add(205, "contents manual", [1, "--title", "Table of Contents", "--prompt", "Type chapter title (level {level})"],
        "layout-edit", ("manual", None))
    for n, where in ((171, "footer"), (184, "header")):
        for offset, template, align, bold in (
                (0, "Page {PAGE} of {NUMPAGES}", "left", True),
                (1, "[{PAGE}]", "center", False),
                (3, "{PAGE}", "left", False)):
            args = [1, where, "--text", template, "--align", align, *(["--bold"] if bold else [])]
            add(n+offset, "sections story", args, "layout-edit", ("number", (where, template, align, bold)))
    for n, template, bold in [(180, "Page {PAGE} of {NUMPAGES}", True), (181, "{PAGE}", False),
                              (182, "~ {PAGE} ~", False)]:
        add(n, "sections body-number", [1, "--text", template, *(["--bold"] if bold else [])],
            "layout-edit", ("number", ("body", template, None, bold)))
    add(224, "sections remove-watermarks", [], "layout-edit", ("watermark", None))
    add(14, "review accept → review remove-comments → sections remove-watermarks → sections story",
        [["--part", "all", "--stop-tracking"], [], [], [1, "footer", "--clear"]],
        "layout-edit", ("final", "accept"), track="compositional")
    add(15, "review reject → review remove-comments → sections story → sections story",
        [["--part", "all", "--stop-tracking"], ["--resolved"], [1, "header", "--clear"], [1, "footer", "--clear"]],
        "layout-edit", ("final", "reject"), track="compositional")


def part(z, doc, kind):
    from lxml import etree as et
    ref, = [r for r in doc.iter(W+kind+"Reference") if r.get(W+"type") == "default"]
    link, = [r for r in et.fromstring(z.read(REL)) if r.get("Id") == ref.get(R+"id")]
    require(link.get("Type").endswith("/"+kind) and link.get("TargetMode") != "External", "wrong story link")
    return et.fromstring(z.read("word/"+link.get("Target")))


def codes(root):
    return [(e.text or "").strip() for e in root.iter(W+"instrText")]


def require_no_mark(z):
    from lxml import etree as et
    headers = [et.fromstring(z.read(p)) for p in z.namelist() if p.startswith("word/header") and p.endswith(".xml")]
    require(headers and not any(n.get("id", "").startswith("PowerPlusWaterMarkObject")
                                 for h in headers for n in h.iter()), "remaining text watermark")


def check(original, z, before, after, changed, exp):
    from lxml import etree as et
    kind, value = exp
    if kind in ("remove", "break", "rule"):
        require(changed == {DOC}, "unrelated package parts changed")
    if kind in {"citation", "bibliography", "citation-style", "compound"}:
        source = "customXml/item1.xml"
        old = et.fromstring(original.read(source))
        new = et.fromstring(z.read(source))
        require([et.tostring(e) for e in old] == [et.tostring(e) for e in new], "embedded sources changed")
        if kind == "citation-style":
            require(changed == {source} and new.get("StyleName") == value and
                    new.get("SelectedStyle").startswith("\\"+value), "wrong citation style")
            return
        if kind != "compound":
            require(changed == {DOC}, "unexpected citation parts")
        body = after.find(W+"body")
        if kind in {"citation", "compound"}:
            require(codes(body[0]) == ["CITATION "+value] and old.findtext("{*}Source/{*}Tag") == value,
                    "wrong citation source or location")
        if kind in {"bibliography", "compound"}:
            require(codes(after).count("BIBLIOGRAPHY") == 1, "missing bibliography")
            if value is None:
                require(plain(before) == plain(after) and codes(body[1]) == ["BIBLIOGRAPHY"]
                        and [plain(n) for n in body[:3]] == ["Alpha TARGET", "", " Omega."],
                        "bibliography must have its own paragraph at the insertion point")
            else:
                block = body[0 if kind == "bibliography" else -2]
                require(block.tag == W+"sdt" and plain(block) == ("Bibliography" if kind == "compound" else value)
                        and block.find(".//"+W+"bibliography") is not None, "bibliography heading or control")
        if kind == "compound":
            for where in ("header", "footer"):
                require(codes(part(z, after, where)) == ["PAGE"], "missing page number")
            for name, label in (("footnote", "This is a footnote."), ("endnote", "This is an endnote.")):
                ref, = after.iter(W+name+"Reference")
                notes = et.fromstring(z.read("word/"+name+"s.xml"))
                row, = [e for e in notes if e.get(W+"id") == ref.get(W+"id")]
                require(plain(row).strip() == label and plain(body[1]) == plain(before), "note or body differs")
    elif kind == "property":
        require(plain(before) == plain(after) and "docProps/core.xml" not in changed, "body or metadata changed")
        header = part(z, after, "header")
        if value == "FILENAME":
            require(codes(header) == ["FILENAME"] and plain(header) == "pred.docx", "bad filename or full path")
        else:
            field = "creator" if value == "AUTHOR" else "title"
            current = et.fromstring(original.read("docProps/core.xml")).findtext("{*}"+field)
            binding, = header.iter(W+"dataBinding")
            require(current and plain(header) == current and binding.get(W+"xpath").endswith(":"+field+"[1]")
                    and binding.get(W+"storeItemID") == "{6C3C8BC8-F283-45AE-878A-BAB7291924A1}", "property binding")
    elif kind == "break":
        require(plain(after) == plain(before), "break altered text")
        stream = "".join((n.text or "") if n.tag == W+"t" else "\f" if n.get(W+"type") == "page" else "\n"
                         for n in after.iter(W+"t", W+"br"))
        require(stream == plain(before).replace("TARGET", "TARGET"+"\f"*value), "wrong page break position")
    elif kind == "rule":
        ps = after.findall(W+"body/"+W+"p")
        require([plain(p) for p in ps] == ["Alpha TARGET", "", " Omega."] and plain(before) == plain(after),
                "wrong rule position or lost prose")
        rect, = after.iter("{urn:schemas-microsoft-com:vml}rect")
        require(next(rect.iterancestors(W+"p")) is ps[1] and
                rect.get("{urn:schemas-microsoft-com:office:office}hr") == "t" and
                rect.get("style") == "width:468pt;height:1.5pt", "expected a full-width horizontal rule")
        require(et.tostring(before.find(W+"body/"+W+"sectPr")) == et.tostring(after.find(W+"body/"+W+"sectPr")),
                "section layout changed")
    elif kind == "zones":
        glossary = "word/glossary/document.xml"
        require(changed == {DOC, REL, "[Content_Types].xml", glossary, "word/"+value+"1.xml"},
                "unexpected changes outside selected story")
        story = part(z, after, value)
        p, = story.iter(W+"p")
        require(plain(after) == plain(before) and codes(before) == codes(after), "body changed")
        require([n.tag for n in p] == [W+"pPr", W+"sdt", W+"r", W+"sdt", W+"r", W+"sdt"],
                "expected left, centre, right placeholders with two separators")
        require([(n.get(W+"alignment"), n.get(W+"relativeTo")) for n in p.iter(W+"ptab")] ==
                [("center", "margin"), ("right", "margin")], "wrong alignment tabs")
        require([(n.get(W+"val"), n.get(W+"pos")) for n in p.iter(W+"tab")] ==
                [("center", "4680"), ("right", "9360")], "wrong fallback positions")
        entry, = et.fromstring(z.read(glossary)).iter(W+"docPart")
        name = entry.find(W+"docPartPr/"+W+"name").get(W+"val")
        controls = p.findall(W+"sdt/"+W+"sdtPr")
        require(plain(entry) == "[Type here]" and [plain(n) for n in p.findall(W+"sdt")] == [plain(entry)]*3
                and len({n.find(W+"id").get(W+"val") for n in controls}) == 3
                and all(n.find(W+"showingPlcHdr") is not None and
                        n.find(W+"placeholder/"+W+"docPart").get(W+"val") == name for n in controls),
                "not three distinct editable prompts")
    elif kind == "clear":
        require(plain(after) == plain(before) and codes(before) == codes(after), "changed body or field")
        require(plain(part(original, before, value)) and not plain(part(z, after, value)), "story not cleared")
        other = "footer" if value == "header" else "header"
        require(et.tostring(part(original, before, other)) == et.tostring(part(z, after, other)), "other story changed")
    elif kind == "remove":
        a, b = before.find(W+"body"), after.find(W+"body")
        require(any(c.startswith("TOC ") for c in codes(a)) and not any(c.startswith("TOC ") for c in codes(b)),
                "unexpected TOC")
        require([et.tostring(p) for p in a[:9]+a[12:]] == [et.tostring(p) for p in b],
                "non-TOC content or index changed")
    elif kind == "manual":
        glossary = "word/glossary/document.xml"
        require(changed == {DOC, REL, "word/styles.xml", glossary, "[Content_Types].xml"},
                "unexpected manual TOC parts")
        body = after.find(W+"body")
        block = body[0]
        rows = block.find(W+"sdtContent")
        require(block.tag == W+"sdt" and len(rows) > 1 and plain(rows[0]) == "Table of Contents"
                and not list(block.iter(W+"fldChar", W+"fldSimple", W+"hyperlink")), "expected independent contents")
        require([et.tostring(n) for n in body[1:]] == [et.tostring(n) for n in before.find(W+"body")],
                "manual TOC altered the document")
        definitions = {n.find(W+"docPartPr/"+W+"name").get(W+"val"): plain(n)
                       for n in et.fromstring(z.read(glossary)).iter(W+"docPart")}
        for row in rows[1:]:
            label, page = row.findall(W+"sdt")
            for control in (label, page):
                ref = control.find(W+"sdtPr/"+W+"placeholder/"+W+"docPart")
                require(ref is not None and plain(control) and plain(control) == definitions[ref.get(W+"val")]
                        and control.find(W+"sdtPr/"+W+"showingPlcHdr") is not None, "missing editable placeholder")
            tab = row.find(W+"pPr/"+W+"tabs/"+W+"tab")
            require(plain(label) != plain(page) and not plain(page).isnumeric()
                    and tab.get(W+"val") == "right" and tab.get(W+"leader") == "dot"
                    and int(tab.get(W+"pos", "0")) > 0, "manual label, tab or page differs")
    elif kind == "toc":
        require(changed == {DOC, "word/styles.xml"}, "unexpected TOC parts")
        styles = et.fromstring(z.read("word/styles.xml"))
        title, = [s for s in styles.iter(W+"style") if s.get(W+"styleId") == "TOCHeading"]
        require(title.find(W+"pPr/"+W+"outlineLvl").get(W+"val") == "9", "TOC includes its title")
        styles.remove(title)
        require(et.tostring(styles) == et.tostring(et.fromstring(original.read("word/styles.xml"))), "styles changed")
        a, b = before.find(W+"body"), after.find(W+"body")
        toc = b[0].find(W+"sdtContent")
        require(toc[0].find(W+"pPr/"+W+"pStyle").get(W+"val") == "TOCHeading", "wrong heading style")
        require(toc is not None and plain(toc[0]) == value and codes(toc)[0].startswith('TOC \\o "1-3"'), "wrong title or field")
        titles = [plain(p) for p in a.findall(W+"p") if p.find(W+"pPr/"+W+"pStyle") is not None]
        require(titles and [plain(p) for p in toc[1:]] == titles, "wrong cached headings")
        require([plain(p) for p in a] == [plain(p) for p in b[1:]], "body content changed")
        refs = [n.get(W+"anchor") for n in toc.iter(W+"hyperlink")]
        require(len(refs) == len(titles) == len(set(refs)) and refs == [m.get(W+"name") for m in b.iter(W+"bookmarkStart")]
                and [f.split()[1] for f in codes(toc)[1:] if f.startswith("PAGEREF")] == refs, "wrong TOC targets")
    elif kind == "number":
        where, template, align, bold = value
        story = after if where == "body" else part(z, after, where)
        p, = story.iter(W+"p")
        label = ""
        in_field = False
        for n in p.iter(W+"fldChar", W+"instrText", W+"t"):
            if n.tag == W+"fldChar":
                in_field = n.get(W+"fldCharType") != "end"
            elif n.tag == W+"instrText":
                label += "{"+n.text.strip()+"}"
                if bold:
                    require(n.getparent().find(W+"rPr/"+W+"b") is not None, "missing number emphasis")
            elif not in_field:
                label += n.text or ""
        require(label == template and not in_field, "wrong number format")
        if align:
            require(p.find(W+"pPr/"+W+"jc").get(W+"val") == align and plain(after) == plain(before),
                    "wrong number alignment or changed body")
    elif kind == "watermark":
        require(all(p.startswith("word/header") for p in changed), "unexpected changes outside headers")
        require_no_mark(z)
    elif kind == "final":
        accept = value == "accept"
        require(not list(after.iter(W+"ins", W+"del")) and plain(after) == (
            "Alpha MODIFIED Omega." if accept else "Alpha TARGET Omega."), "revision resolution differs")
        require(not plain(part(z, after, "footer")), "footer still present")
        require(not list(et.fromstring(z.read("word/settings.xml")).iter(W+"trackRevisions")), "tracking on")
        if accept:
            require_no_mark(z)
            require("word/comments.xml" not in z.namelist() and not list(after.iter(W+"commentReference")),
                    "comments remain")
        else:
            require(not plain(part(z, after, "header")), "header still present")
            require(plain(et.fromstring(z.read("word/comments.xml"))) == "Normal comment." and
                    [r.get(W+"id") for r in after.iter(W+"commentReference")] == ["3"], "wrong thread retained")
    else:
        raise ValueError("unknown layout check")
