"""Check saved field results. Keep offline citation previews separate from desktop answers."""
from hashlib import sha256
import json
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


def previous_refreshes(folder, rows):
    """Accept a prior desktop run only as a source of candidates, never as a score."""
    if not folder:
        return {}
    actions = {r["case_id"]: refresh_flag((r["track"], r["line"])) for r in rows}
    records = {}
    for line in (folder/"refreshed.jsonl").read_text(encoding="utf-8-sig").splitlines():
        row = json.loads(line)
        code = row["id"]
        require(code not in records and actions.get(code) and actions[code] == row["action"],
                "unexpected or repeated refresh record")
        require(re.fullmatch(r"\d+(?:\.\d+){2,3}", row["word"]) and
                all(re.fullmatch("[0-9a-f]{64}", row[k]) for k in ("input_sha256", "result_sha256")),
                "incomplete desktop record")
        records[code] = row
    return records


def refresh_or_reuse(args, key, case, source, dest, previous):
    """Always recheck a saved field result against this run's exact unrefreshed input."""
    digest = sha256(source.read_bytes()).hexdigest()
    action = refresh_flag(key)
    out = dest/"refreshed.docx"
    if previous and digest == previous["input_sha256"]:
        result = (args.reuse_refresh/key[0]/case/"pred.docx").read_bytes()
        require(sha256(result).hexdigest() == previous["result_sha256"], "changed desktop answer")
        out.write_bytes(result)
        version = previous["word"]
        origin = "rechecked"
    elif getattr(args, "word", False):
        version = refresh(args.skill, source, out, action)
        origin = "desktop"
    else:
        return None, None
    check_result(key, source, out)
    return out, dict(id=case, input_sha256=digest, result_sha256=sha256(out.read_bytes()).hexdigest(),
                     word=version, action=action, origin=origin)


def refresh(skill, source, out, action):
    tool = (Path(skill)/"scripts/word_refresh.py").resolve()
    if not tool.is_file():
        raise NotImplementedError(tool.name)
    p = subprocess.run([sys.executable, "-X", "utf8", tool, source.resolve(), out.resolve(), action],
                       cwd=out.parent, capture_output=True, encoding="utf-8")
    require(p.returncode == 0, p.stderr.strip().splitlines()[-1] if p.stderr.strip() else "Word refresh failed")
    version = json.loads(p.stdout)["word"]
    require(re.fullmatch(r"\d+(?:\.\d+){2,3}", version), "missing desktop Word build")
    return version


def previews():
    """Reproduce offline results on three public pending inputs. Never promote them to predictions."""
    import argparse
    from collections import Counter
    from tempfile import TemporaryDirectory
    from probes import inspect_output, publish
    from wordeval import SKILL, cases
    sys.path.insert(0, str(SKILL/"scripts"))
    from validate_docx import Schemas, audit
    from word_refresh import preflight

    parser = argparse.ArgumentParser(description=previews.__doc__)
    parser.add_argument("root", type=Path, help="WordEval 1.0.0 root")
    parser.add_argument("run", type=Path, help="previous --probe directory")
    parser.add_argument("out", type=Path, help="new preview directory")
    parser.add_argument("--ieee-csl", type=Path, required=True)
    parser.add_argument("--schemas", type=Path)
    args = parser.parse_args()
    schema = Schemas(args.schemas) if args.schemas else None
    style = sha256(args.ieee_csl.read_bytes()).hexdigest()
    require(style == "c8f17757889a834a38165e791994e9f0b79e228fc909c797876b6ca6f6138737",
            "unexpected IEEE style revision")
    records = [json.loads(line) for line in (args.run/"checks.jsonl").read_text(encoding="utf-8").splitlines()]
    selected = {("atomic", 101), ("atomic", 138), ("compositional", 17)}
    rows = [r for r in cases(args.root) if (r["track"], r["line"]) in selected]
    require(len(rows) == len(selected), "incomplete citation preview set")
    args.out.mkdir(parents=True)
    with (args.out/"previews.jsonl").open("x", encoding="utf-8") as log, TemporaryDirectory() as tmp:
        for row in rows:
            case = row["case_id"]
            key = row["track"], row["line"]
            matches = [r for r in records if r["id"] == case]
            require(len(matches) == 1 and (matches[0]["track"], matches[0]["line"]) == key, "unexpected probe record")
            source = args.run/key[0]/case/"pending.docx"
            digest = sha256(source.read_bytes()).hexdigest()
            require(matches[0].get("pending_sha256") == digest, "pending input changed")
            flags = ["--csl", args.ieee_csl.resolve()] if key == ("atomic", 138) else ["--author-date"]
            out = Path(tmp)/(case+".docx")
            cmd = [sys.executable, "-X", "utf8", SKILL/"scripts/citations.py", "render", source.resolve(),
                   out, "--all-sources", *flags]
            result = subprocess.run(cmd, cwd=tmp, capture_output=True, encoding="utf-8", timeout=60)
            require(result.returncode == 0, result.stderr.strip())
            check_result(key, source, out)
            with ZipFile(source) as src, ZipFile(out) as doc:
                require(preflight(src) == preflight(doc), "field counts changed")
                require(src.namelist() == doc.namelist() and
                        all(src.read(n) == doc.read(n) for n in src.namelist() if n != DOC), "other parts changed")
            info = inspect_output(out, schema, Counter(audit(source, schema)[0]))
            saved = publish(out, args.out/out.name)
            print(json.dumps(dict(id=case, track=key[0], line=key[1], pending_sha256=digest, preview_sha256=saved,
                                  style=style if flags[0] == "--csl" else "author-date", **info)), file=log)
    print("Offline previews checked:", len(rows))


if __name__ == "__main__":
    previews()
