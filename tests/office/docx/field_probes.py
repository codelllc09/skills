"""Word-only pagination and citation checks. Read the persisted results, not just field names."""
from pathlib import Path
import re
import subprocess
import sys
from zipfile import ZipFile

from probes import DOC, W, plain, require


def refresh_flag(key):
    track, n = key
    if track == "atomic":
        if n == 109:
            return "--index"
        if 200 <= n <= 204:
            return "--toc"
        if n == 101 or 134 <= n <= 140:
            return "--bibliography"
    if key == ("compositional", 17):
        return "--bibliography"


def check_result(key, original, path):
    from format_checks import fields
    from package_io import xml
    from review import text
    from word_refresh import signature

    with ZipFile(original) as before, ZipFile(path) as saved:
        require(signature(before) == signature(saved), "body, fields or object inventory changed on refresh")
        doc = xml(saved, DOC)
        cache = {}
        for field in fields(doc):
            if field.depth or field.kind not in {"TOC", "INDEX", "CITATION", "BIBLIOGRAPHY"}:
                continue
            require(field.kind not in cache, "duplicate reference field")
            first, last = (next(n.iterancestors(W+"p")) for n in (field.start, field.end))
            container = first.getparent()
            require(last.getparent() is container, "unexpected field boundaries")
            cache[field.kind] = container[container.index(first):container.index(last)+1]
        flag = refresh_flag(key)
        if flag == "--toc":
            items = []
            for p in cache["TOC"]:
                line = text(p).strip()
                if not line:
                    continue
                style = p.find(W+"pPr/"+W+"pStyle")
                level = style.get(W+"val") if style is not None else ""
                items.append((level, *line.rsplit("\t", 1)))
            rows = [("TOC1", "Section 1", "2"), ("TOC2", "Subsection 1.1", "2"), ("TOC1", "Section 2", "2")]
            if key[1] < 203:
                rows.insert(2, ("TOC"+str(key[1]-199), "Alpha TARGET Omega.", "2"))
            require(items == rows, "saved TOC title, level or page differs")
        elif flag == "--index":
            entries = [plain(p).strip() for p in cache["INDEX"]]
            require([s for s in entries if "," in s] == ["Apple, 1", "Banana, 1", "Cherry, 1"],
                    "stale index entries or pages")
        elif flag == "--bibliography":
            from citations import B, sources
            from native import Parts
            _, current, records = sources(Parts(saved))
            _, previous, prior = sources(Parts(before))
            require(list(records) == list(prior) and current.get("StyleName") == previous.get("StyleName"),
                    "source tags or bibliography style changed")
            for name, node in records.items():
                for attr in ("Title", "Year", "Publisher"):
                    require(node.findtext(B+attr) == prior[name].findtext(B+attr), "source changed")
            if key in {("atomic", 140), ("compositional", 17)}:
                require("Smith" in plain(cache["CITATION"][0]), "missing in-text citation")
            if key != ("atomic", 140):
                result = " ".join(plain(p) for p in cache["BIBLIOGRAPHY"])
                require(all(s in result for s in ("Smith", "Sample Book Title", "2020")), "incomplete bibliography")
                if key == ("atomic", 101):
                    outside = [p for p in doc.find(W+"body").findall(W+"p") if p not in cache["BIBLIOGRAPHY"]]
                    require([plain(p) for p in outside] == ["Alpha TARGET", " Omega."] and
                            not any(p.find(W+"pPr/"+W+k) is not None for p in outside for k in ("ind", "pStyle")),
                            "bibliography leaked into surrounding prose")
                if key == ("atomic", 138):
                    require(re.search(r"\[\s*1\s*\]", result) is not None, "missing numeric citation label")


def refresh(skill, source, dest, key):
    tool = (Path(skill)/"scripts/word_refresh.py").resolve()
    if not tool.is_file():
        raise NotImplementedError(tool.name)
    out = dest/"refreshed.docx"
    p = subprocess.run([sys.executable, "-X", "utf8", tool, source.resolve(), out.resolve(), refresh_flag(key)],
                       cwd=dest, capture_output=True, encoding="utf-8")
    require(p.returncode == 0, p.stderr.strip().splitlines()[-1] if p.stderr.strip() else "Word refresh failed")
    check_result(key, source, out)
    return out
