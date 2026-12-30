"""Resolve the presentation main type without changing shared package utilities."""
from urllib.parse import unquote
from zipfile import ZipFile

from lxml import etree as ET
from package_io import CT, TYPES, xml

MAIN = "ppt/presentation.xml"
PREFIX = "application/vnd.openxmlformats-officedocument.presentationml."
MIME = {".pptx": PREFIX+"presentation.main+xml", ".potx": PREFIX+"template.main+xml"}
ASCII_LOWER = str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz")


def part_name(entry):
    return unquote(entry.get("PartName", "").removeprefix("/"))


def declaration(types, part):
    """OPC 7.2.3.5. An explicit override wins, even if it is wrong."""
    key = part.translate(ASCII_LOWER)
    entries = [e for e in types.findall(CT+"Override") if part_name(e).translate(ASCII_LOWER) == key]
    if not entries and "." in key.rsplit("/", 1)[-1]:
        ext = key.rsplit(".", 1)[1]
        entries = [e for e in types.findall(CT+"Default") if e.get("Extension", "").translate(ASCII_LOWER) == ext]
    if len(entries) == 1:
        return entries[0]


def template_types(package):
    """Convert just the main part. Other parts may depend on the XML default."""
    names = package.namelist()
    if MAIN not in names or any("vbaproject" in n.lower() for n in names):
        raise ValueError("expected a non-macro template")
    types = xml(package, TYPES)
    entry = declaration(types, MAIN)
    if types.tag != CT+"Types" or entry is None or entry.get("ContentType") != MIME[".potx"]:
        raise ValueError("file is not the requested template type")
    if entry.tag == CT+"Default":
        entry = ET.SubElement(types, CT+"Override")
    entry.set("PartName", "/"+MAIN)
    entry.set("ContentType", MIME[".pptx"])
    return types


def audit_presentation(path, schemas=None):
    from validate import audit
    issues, checked, skipped = audit(path, schemas)
    expected = MIME.get(path.suffix.lower())
    # The shared check currently looks only for a case-sensitive Override.
    reason = "content type does not match extension"
    part = next((item[0] for item in issues if item[1] == reason), None)
    if not part or not expected:
        return issues, checked, skipped
    with ZipFile(path) as package:
        entry = declaration(xml(package, TYPES), part)
        key = part.translate(ASCII_LOWER)
        matches = [n for n in package.namelist() if n.translate(ASCII_LOWER) == key]
        if matches != [part] or entry is None or entry.get("ContentType") != expected:
            return issues, checked, skipped
    resolved = {(part, reason), (part, "no content type")}
    if entry.tag == CT+"Override":
        resolved.add((part_name(entry), "content type for missing part"))
    return [issue for issue in issues if issue not in resolved], checked, skipped
