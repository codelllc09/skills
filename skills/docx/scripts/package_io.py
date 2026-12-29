"""Minimal package operations shared by the standalone Office skills."""
from copy import copy
from pathlib import Path
import posixpath
import re
import shutil
from urllib.parse import unquote, urlsplit
from zipfile import ZipFile, ZIP_DEFLATED

from lxml import etree as ET

CT = "{http://schemas.openxmlformats.org/package/2006/content-types}"
REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"
RID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
TYPES = "[Content_Types].xml"


def parse(data):
    root = ET.fromstring(data, ET.XMLParser(resolve_entities=False, no_network=True))
    if root.getroottree().docinfo.doctype:
        raise ValueError("unexpected DTD")
    return root


def xml(package, path):
    return parse(package.read(path))


def dump(root):
    return ET.tostring(root, encoding="UTF-8", xml_declaration=True, standalone=True)


def relpath(part):
    parent, name = posixpath.split(part)
    return posixpath.join(parent, "_rels", name+".rels")


def target(part, ref):
    link = urlsplit(ref)
    if link.scheme or link.netloc or "\\" in ref or re.search(r"%(?:2f|5c)", ref, re.I):
        raise ValueError(f"{part}: invalid internal relationship")
    path = unquote(link.path)
    if not path:
        return part
    path = posixpath.normpath(posixpath.join(posixpath.dirname(part), path)).lstrip("/")
    if not path or path in (".", "..") or path.startswith("../"):
        raise ValueError(f"{part}: invalid package path")
    return path


def editable(package):
    names = package.namelist()
    if len(set(names)) != len(names):
        raise ValueError("duplicate package entries")
    if any(n.lower().startswith("_xmlsignatures/") for n in names):
        raise ValueError("refusing to invalidate a signed package")


def check_conversion(package):
    """Avoid resolving linked content in headless previews and calculation copies."""
    for name in package.namelist():
        if not name.endswith(".rels"):
            continue
        for rel in xml(package, name).findall(REL+"Relationship"):
            if rel.get("TargetMode") != "External":
                continue
            if (rel.get("Type", "").endswith("/hyperlink")
                    and urlsplit(rel.get("Target", "")).scheme in ("https", "http", "mailto")):
                continue
            raise ValueError(f"{name}: linked content requires separate review before conversion")


def save(package, output, changes, *, keep=None):
    """Write a new file. Reopen only changed entries so a local edit stays local."""
    editable(package)
    output = Path(output)
    data = {n: item if isinstance(item, bytes) else dump(item) for n, item in changes.items()
            if keep is None or n in keep}
    with output.open("xb") as stream:
        try:
            with ZipFile(stream, "w", compression=ZIP_DEFLATED) as out:
                for info in package.infolist():
                    name = info.filename
                    if keep is None or name in keep:
                        if name in data:
                            out.writestr(copy(info), data[name])
                        else:
                            with package.open(info) as src, out.open(copy(info), "w") as dst:
                                shutil.copyfileobj(src, dst, 512*1024)
                for name in sorted(data.keys() - set(package.namelist())):
                    out.writestr(name, data[name])
            stream.flush()
            with ZipFile(output) as check:
                for name, value in data.items():
                    if check.read(name) != value:
                        raise ValueError(f"{name}: saved data differs")
        except BaseException:
            stream.close()
            output.unlink(missing_ok=True)
            raise


def template_main(package, source, output):
    """Materialize a non-macro Office template, preserving its other parts."""
    options = {
        ".dotx": (".docx", "word/document.xml", "wordprocessingml", "document"),
        ".potx": (".pptx", "ppt/presentation.xml", "presentationml", "presentation"),
        ".xltx": (".xlsx", "xl/workbook.xml", "spreadsheetml", "sheet"),
    }
    suffix = source.suffix.lower()
    if suffix not in options or output.suffix.lower() != options[suffix][0]:
        raise ValueError("use .dotx to .docx, .potx to .pptx or .xltx to .xlsx")
    _, main, family, kind = options[suffix]
    if main not in package.namelist() or any("vbaproject" in p.lower() for p in package.namelist()):
        raise ValueError("expected a non-macro template")
    types = xml(package, TYPES)
    prefix = "application/vnd.openxmlformats-officedocument." + family + "."
    entries = [e for e in types if e.get("PartName") == "/"+main]
    if len(entries) != 1 or entries[0].get("ContentType") != prefix+"template.main+xml":
        raise ValueError("file is not the requested template type")
    entries[0].set("ContentType", prefix+kind+".main+xml")
    return types


if __name__ == "__main__":
    import argparse
    from zipfile import BadZipFile

    parser = argparse.ArgumentParser(description="Create a new document from a DOTX, POTX or XLTX template.")
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        with ZipFile(args.source) as package:
            save(package, args.output, {TYPES: template_main(package, args.source, args.output)})
    except (BadZipFile, KeyError, ValueError, OSError, ET.XMLSyntaxError) as exc:
        raise SystemExit(str(exc)) from None
