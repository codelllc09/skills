"""Prepare an optional local schema set. Only the explicit preparation command downloads files."""
import argparse
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from lxml import etree as ET

from package_io import CT, REL, TYPES, parse, xml
from validate import Schemas

ECMA = "https://ecma-international.org/wp-content/uploads/ECMA-376-"
DC = "https://www.dublincore.org/schemas/xmls/qdc/2003/04/02/"
FILES = {
    "part4.zip": (ECMA+"4_5th_edition_december_2016.zip",
                  "bd25da1109f73762356596918bf5ff8b74a1331642dba5f1c1d1dfc6bed34ecd"),
    "part2.zip": (ECMA+"2_5th_edition_december_2021.zip",
                  "1d489dc491168ea1f9e9a59063acc8dd5f02b4ad1d21aa7ec19ba9a58d020c70"),
    "dc.xsd": (DC+"dc.xsd", "bc1d454db1bb20dfb1867a3fe0cf007775fc4afa33a5df425c12d854f049f1f6"),
    "dcterms.xsd": (DC+"dcterms.xsd", "6328c8b574c166f8ebc28d07231e6ee47121e9791689b70c3afa665f22099fed"),
    "dcmitype.xsd": (DC+"dcmitype.xsd", "4980845d0bedcf45e707fa64eb47492ae4f95ac4ae42f5c3c68b58c0bc9e8e49"),
    "xml.xsd": ("https://www.w3.org/2001/03/xml.xsd",
                "0ed94db44402526e7a683424d0bd4b65e5bc50e65d9b9a762b11b30bae06d0c8"),
}


def checked(path):
    limit = 12_000_000 if path.suffix == ".zip" else 200_000
    with path.open("rb") as stream:
        data = stream.read(limit)
        if stream.read(1) or sha256(data).hexdigest() != FILES[path.name][1]:
            raise ValueError("unexpected schema file: "+path.name)
    return data


class PackageSchemas(Schemas):
    def __init__(self, folder):
        super().__init__(folder/"part4.zip")
        with ZipFile(BytesIO(checked(folder/"part2.zip"))) as outer:
            with ZipFile(BytesIO(outer.read("OpenPackagingConventions-XMLSchema.zip"))) as schemas:
                for name in ("opc-coreProperties.xsd", "opc-relationships.xsd", "opc-contentTypes.xsd"):
                    data = schemas.read(name)
                    self.names[parse(data).get("targetNamespace")] = name
                    self.files[name] = data
        # The 2021 archive imports three Dublin Core definitions and xml:lang
        # by older identifiers. Resolve only the pinned local bytes.
        for name in ("dc.xsd", "dcterms.xsd", "dcmitype.xsd"):
            data = checked(folder/name)
            self.files[name] = self.files["http://dublincore.org/schemas/xmls/qdc/2003/04/02/"+name] = data
        self.files["http://www.w3.org/2001/03/xml.xsd"] = checked(folder/"xml.xsd")
        self.relationships = self.for_root(ET.Element(REL+"Relationships"))
        self.types = self.for_root(ET.Element(CT+"Types"))
        self.for_root(ET.Element("{http://schemas.openxmlformats.org/package/2006/metadata/core-properties}coreProperties"))

    def check_package(self, package, checked_parts, issues):
        # The generic XML pass already handles core properties.
        for name in package.namelist():
            if name == TYPES or name.endswith(".rels"):
                schema = self.types if name == TYPES else self.relationships
                checked_parts.append(name)
                if not schema.validate(xml(package, name)):
                    issues.extend((name, "schema", e.path, e.type_name) for e in schema.error_log)


def prepare(folder):
    from urllib.request import Request, urlopen
    if folder.exists():
        raise ValueError("use a new schema directory")
    with TemporaryDirectory(dir=folder.parent) as tmp:
        staging = Path(tmp)/"schemas"
        staging.mkdir()
        for name, (url, _) in FILES.items():
            path = staging/name
            request = Request(url, headers={"User-Agent": "PPTX-Schema-Check/1.0"})
            try:
                with urlopen(request, timeout=45) as response:
                    path.write_bytes(response.read(12_000_001))
            except OSError as exc:
                raise ValueError(f"cannot fetch {name} from {url}: {exc}") from exc
            checked(path)
        PackageSchemas(staging)
        staging.rename(folder)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    try:
        prepare(parser.parse_args().directory)
    except (OSError, ValueError, ET.LxmlError) as exc:
        raise SystemExit(str(exc)) from None
