"""Check OOXML parts and links. Optionally check Transitional XML against a local ECMA-376 archive."""
import argparse
from collections import Counter
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import posixpath
from urllib.parse import unquote
from zipfile import BadZipFile, ZipFile

from lxml import etree as ET
from format_checks import Checks
from package_io import CT, REL, RID, TYPES, parse, relpath, target, xml

MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
STRICT_R = "{http://purl.oclc.org/ooxml/officeDocument/relationships}"
ARCHIVE = "OfficeOpenXML-XMLSchema-Transitional.zip"
DIGEST = "d34187520749998af306faf1b730e568b0ca6d88ad24638a407c0a9bb4ca04fc"
# The Word and math schemas reference xml:space without supplying a schemaLocation.
SPACE = b"""<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema"
  targetNamespace="http://www.w3.org/XML/1998/namespace">
  <xs:attribute name="space"><xs:simpleType><xs:restriction base="xs:NCName">
  <xs:enumeration value="default"/><xs:enumeration value="preserve"/>
  </xs:restriction></xs:simpleType></xs:attribute></xs:schema>"""


class Schemas(ET.Resolver):
    def __init__(self, path):
        super().__init__()
        with ZipFile(path) as archive:
            if ARCHIVE in archive.namelist():
                if archive.getinfo(ARCHIVE).file_size > 2_000_000:
                    raise ValueError("unexpected schema archive")
                data = archive.read(ARCHIVE)
            else:
                if path.stat().st_size > 2_000_000:
                    raise ValueError("expected the Part 4 archive or its XMLSchema zip")
                data = path.read_bytes()
        if sha256(data).hexdigest() != DIGEST:
            raise ValueError("expected ECMA-376 Part 4 fifth edition (2016) Transitional schemas")
        self.files = {"space.xsd": SPACE}
        self.names = {}
        self.compiled = {}
        self.parser = ET.XMLParser(no_network=True, resolve_entities=False)
        self.parser.resolvers.add(self)
        with ZipFile(BytesIO(data)) as inner:
            for name in inner.namelist():
                src = inner.read(name).replace(b'namespace="http://www.w3.org/XML/1998/namespace"/>',
                    b'namespace="http://www.w3.org/XML/1998/namespace" schemaLocation="space.xsd"/>')
                self.files[name] = src
                self.names[parse(src).get("targetNamespace")] = name

    def resolve(self, url, public_id, context):
        if url not in self.files:
            raise ValueError("schema import outside the supplied archive")
        return self.resolve_string(self.files[url], context)

    def for_root(self, root):
        name = self.names.get(ET.QName(root).namespace)
        if name is None:
            return None
        if name not in self.compiled:
            doc = ET.fromstring(self.files[name], self.parser, base_url=name)
            self.compiled[name] = ET.XMLSchema(doc)
        return self.compiled[name]


def preprocess(root, inherited=frozenset()):
    """Check the base markup only. Keep the document itself untouched."""
    # Excel uses xml:space on rich strings, although the Transitional t type
    # is a simple string. Strip only recognized values from the validation copy.
    space = "{http://www.w3.org/XML/1998/namespace}space"
    if (root.tag == "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}t"
            and root.get(space) in ("preserve", "default")):
        del root.attrib[space]
    ignored = inherited | {root.nsmap[prefix] for prefix in root.get(MC+"Ignorable", "").split()
                           if prefix in root.nsmap}
    for key in list(root.attrib):
        if key.startswith(MC) or ET.QName(key).namespace in ignored:
            del root.attrib[key]
    for child in list(root):
        if not isinstance(child.tag, str):
            continue
        if child.tag == MC+"AlternateContent":
            fallback = child.find(MC+"Fallback")
            if fallback is not None:
                preprocess(fallback, ignored)
                for item in list(fallback):
                    child.addprevious(item)
            root.remove(child)
        elif ET.QName(child).namespace in ignored:
            root.remove(child)
        else:
            preprocess(child, ignored)


def owner(path):
    if path == "_rels/.rels":
        return ""
    folder, filename = posixpath.split(path)
    if posixpath.basename(folder) != "_rels":
        raise ValueError("invalid relationship part: "+path)
    return posixpath.join(posixpath.dirname(folder), filename[:-5])


def audit(path, schemas=None):
    problems = []
    checks = Checks()
    checked, skipped = [], []
    with ZipFile(path) as package:
        names = Counter(i.filename for i in package.infolist() if not i.is_dir())
        for name, count in names.items():
            if count != 1:
                problems.append((name, "duplicate ZIP member"))
        types = xml(package, TYPES)
        if types.tag != CT+"Types":
            raise ValueError("invalid content type manifest")
        defaults, overrides = {}, {}
        for entry in types:
            if entry.tag == CT+"Override":
                name = unquote(entry.get("PartName", "").lstrip("/"))
                table = overrides
                if name not in names:
                    problems.append((name, "content type for missing part"))
            elif entry.tag == CT+"Default":
                name = entry.get("Extension", "").lower()
                table = defaults
            else:
                continue
            if name in table:
                problems.append((name, "duplicate content type"))
            table[name] = entry.get("ContentType")
        links, main = {}, []
        for name in names:
            if name == TYPES:
                continue
            if not (overrides.get(name) or defaults.get(name.rsplit(".", 1)[-1].lower())):
                problems.append((name, "no content type"))
            if not name.endswith(".rels"):
                continue
            part = owner(name)
            if part and part not in names:
                problems.append((name, "missing source part"))
            rels = xml(package, name)
            if rels.tag != REL+"Relationships":
                problems.append((name, "invalid relationship root"))
            ids = links.setdefault(part, {})
            for rel in rels.findall(REL+"Relationship"):
                rid = rel.get("Id", "")
                if not rid or rid in ids or not rel.get("Type") or not rel.get("Target"):
                    problems.append((name, "duplicate or invalid relationship", rid))
                    continue
                ids[rid] = (rel.get("Type").rsplit("/", 1)[-1], None)
                if rel.get("TargetMode") == "External":
                    continue
                dest = target(part, rel.get("Target"))
                role = ids[rid][0]
                ids[rid] = (role, dest)
                expected = getattr(checks, "media_types", {}).get(role)
                if expected and dest in names:
                    mime = overrides.get(dest) or defaults.get(dest.rsplit(".", 1)[-1].lower())
                    if mime != expected:
                        problems.append((dest, "wrong "+role+" content type", mime))
                if dest not in names:
                    problems.append((name, "missing target", rid, dest))
                if not part and rel.get("Type").endswith("/officeDocument"):
                    main.append(dest)
        if len(main) != 1:
            problems.append((relpath(""), "expected one main part"))
        else:
            expected = {".docx": "wordprocessingml.document", ".dotx": "wordprocessingml.template",
                        ".pptx": "presentationml.presentation", ".potx": "presentationml.template",
                        ".xlsx": "spreadsheetml.sheet", ".xltx": "spreadsheetml.template"}.get(path.suffix.lower())
            if expected and not overrides.get(main[0], "").endswith(expected+".main+xml"):
                problems.append((main[0], "content type does not match extension"))
        for name in names:
            if name == TYPES or not name.lower().endswith((".xml", ".vml")):
                continue
            try:
                root = xml(package, name)
            except ET.XMLSyntaxError as exc:
                problems.append((name, "XML syntax", exc.lineno))
                continue
            ids = links.get(name, set())
            for node in root.iter():
                for attr, value in node.attrib.items():
                    if attr.startswith((RID, STRICT_R)) and value and value not in ids:
                        problems.append((name, "missing relationship", value))
            problems.extend(checks.scan(name, root))
            if schemas is None:
                continue
            schema = schemas.for_root(root)
            if schema is None:
                skipped.append(name)
                continue
            checked.append(name)
            preprocess(root)
            if not schema.validate(root):
                for error in schema.error_log:
                    problems.append((name, "schema", error.path, error.type_name))
        problems.extend(checks.finish(links))
    return problems, checked, skipped


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--original", type=Path, help="separate inherited findings from new ones")
    parser.add_argument("--final", action="store_true", help="also fail on inherited findings")
    parser.add_argument("--schemas", type=Path, help="local ECMA-376 Part 4 fifth edition ZIP or its XSD ZIP")
    args = parser.parse_args()
    schemas = Schemas(args.schemas) if args.schemas else None
    issues, checked, skipped = audit(args.source, schemas)
    inherited = []
    if args.original:
        old, _, _ = audit(args.original, schemas)
        current, baseline = Counter(issues), Counter(old)
        inherited = list((current & baseline).elements())
        issues = list((current - baseline).elements())
    if schemas and not checked:
        issues.append(("schema", "no supported parts"))
    print(json.dumps(dict(issues=issues, preexisting=len(inherited), inherited=inherited,
                          schema_checked=len(checked), schema_skipped=skipped), ensure_ascii=False))
    return int(bool(issues or args.final and inherited))


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (BadZipFile, KeyError, ValueError, OSError, ET.LxmlError) as exc:
        raise SystemExit(str(exc)) from None
