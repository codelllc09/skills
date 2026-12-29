"""Cross-check named numbers in Word, PowerPoint and PDF deliverables against one workbook."""
import argparse
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext
from functools import lru_cache
import json
from pathlib import Path
import re
import subprocess
import unicodedata
from zipfile import BadZipFile, ZipFile

from lxml import etree as ET
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException
from openpyxl.utils.cell import range_to_tuple

from package_io import RID, target, xml

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
NUMBER = r"([+-]?(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?)"


def local_file(root, name):
    if not isinstance(name, str) or not name or Path(name).anchor or ".." in Path(name).parts:
        raise ValueError("use files relative to the manifest directory")
    path = (root/name).resolve(strict=True)
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError("expected a file inside the manifest directory")
    return path


def paragraphs(tree, ns):
    for p in tree.iter(ns+"p"):
        yield "".join(t.text or "" for t in p.iter(ns+"t")
                      if next(t.iterancestors(ns+"p")) is p and
                      next(t.iterancestors(W+"del", W+"moveFrom"), None) is None)


@lru_cache(maxsize=16)
def read_page(file, page):
    ext = file.suffix.lower()
    if ext == ".pdf":
        args = ["pdftotext", "-layout", "-enc", "UTF-8"]
        if page is not None:
            args.extend(["-f", str(page), "-l", str(page)])
        result = subprocess.run([*args, str(file), "-"], capture_output=True,
                                timeout=45, check=True, encoding="utf-8")
        return result.stdout.splitlines()
    if ext not in (".docx", ".pptx"):
        raise ValueError("target must be DOCX, PPTX or PDF")
    with ZipFile(file) as package:
        if ext == ".docx":
            if page is not None:
                raise ValueError("Word has no stable page boundaries; use a PDF for page selectors")
            return list(paragraphs(xml(package, "word/document.xml"), W))
        rels = {r.get("Id"): r.get("Target") for r in xml(package, "ppt/_rels/presentation.xml.rels")
                if r.get("Type", "").endswith("/slide") and r.get("TargetMode") != "External"}
        slides = xml(package, "ppt/presentation.xml").findall(P+"sldIdLst/"+P+"sldId")
        result = []
        for i, slide in enumerate(slides, 1):
            if page is None or page == i:
                path = target("ppt/presentation.xml", rels[slide.get(RID+"id")])
                result.extend(paragraphs(xml(package, path), A))
        return result


def normalize(text):
    # Keep separately printed numbers apart, e.g. adjacent PDF table columns.
    normalized = unicodedata.normalize("NFKC", text).replace("−", "-")
    normalized = re.sub(r"(?<=[0-9])\s+(?=[0-9])", "\u2063", normalized)
    return re.sub(r"\s+", "", normalized)


def check_target(root, target, value):
    if not isinstance(target, dict) or set(target) - {"file", "page", "text", "scale", "places"}:
        raise ValueError("invalid target keys")
    page = target.get("page")
    if page is not None and (type(page) is not int or page < 1):
        raise ValueError("page must be a positive integer")
    template = normalize(target["text"])
    if template.count("{value}") != 1 or template == "{value}":
        raise ValueError("use one {value} with surrounding context")
    left, right = template.split("{value}")
    pattern = re.compile(re.escape(left) + r"(?<![0-9.,+\-\u2063])" + NUMBER
                         + r"(?![0-9\u2063]|[.,][0-9])" + re.escape(right))
    file = local_file(root, target["file"])
    matches = [num for line in read_page(file, page) for num in pattern.findall(normalize(line))]
    if not matches:
        return "no matching number"
    if len(matches) != 1:
        return "ambiguous match"
    places = target.get("places")
    scale = Decimal(str(target.get("scale", 1)))
    if not scale.is_finite() or not scale:
        raise ValueError("invalid scale")
    with localcontext() as context:
        context.prec = 50
        expected = value * scale
        if places is not None:
            if type(places) is not int or not 0 <= places <= 12:
                raise ValueError("places must be an integer from 0 to 12")
            expected = expected.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
    return "ok" if Decimal(matches[0].replace(",", "")) == expected else "value mismatch"


def run(manifest):
    config = json.loads(manifest.read_text(encoding="utf-8-sig"), parse_float=Decimal)
    if not isinstance(config, dict) or set(config) != {"book", "checks"} or not config["checks"]:
        raise ValueError("expected book and nonempty checks")
    root = manifest.resolve().parent
    file = local_file(root, config["book"])
    results = []
    book = load_workbook(file, read_only=True, data_only=True, keep_links=False)
    try:
        for rule in config["checks"]:
            if not isinstance(rule, dict) or set(rule) - {"cell", "expected", "targets"} or not rule["targets"]:
                raise ValueError("expected cell, optional expected number, and nonempty targets")
            ref = rule["cell"]
            if not re.fullmatch(r".+!\$?[a-zA-Z]{1,3}\$?[1-9]\d*", ref):
                raise ValueError("source must identify one cell, e.g. Summary!B4")
            name, (col, row, _, _) = range_to_tuple(ref)
            cell = book[name.replace("''", "'")].cell(row, col)
            if type(cell.value) not in (float, int):
                raise ValueError(f"{ref}: missing numeric result")
            value = Decimal(str(cell.value))
            if "expected" in rule and Decimal(str(rule["expected"])) != value:
                results.append(dict(cell=ref, file=config["book"], status="source differs from expected"))
            for i, target in enumerate(rule["targets"], 1):
                status = check_target(root, target, value)
                results.append(dict(cell=ref, target=i, file=target["file"], page=target.get("page"), status=status))
    finally:
        book.close()
        read_page.cache_clear()
    print(json.dumps(results, ensure_ascii=False))
    return int(any(row["status"] != "ok" for row in results))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    try:
        raise SystemExit(run(parser.parse_args().manifest))
    except (BadZipFile, InvalidOperation, InvalidFileException, KeyError, TypeError, ValueError,
            OSError, ET.XMLSyntaxError, subprocess.SubprocessError) as exc:
        raise SystemExit(str(exc)) from None
