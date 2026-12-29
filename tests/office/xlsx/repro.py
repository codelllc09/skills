"""Manual probes for shared checks. No third-party files or calculation engine needed."""
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from lxml import etree as ET

import fixtures

SCRIPTS = Path(__file__).resolve().parents[3]/"skills/xlsx/scripts"


def default_type(folder):
    fixtures.reading(folder)
    src, dst = folder/"reading.xlsx", folder/"default.xlsx"
    types = "[Content_Types].xml"
    with ZipFile(src) as before, ZipFile(dst, "x") as after:
        root = ET.fromstring(before.read(types))
        main = root.find('./{*}Override[@PartName="/xl/workbook.xml"]')
        # Only workbook.xml can inherit the new default. All other XML parts keep their overrides.
        explicit = {node.get("PartName", "").lstrip("/") for node in root}
        assert all(n in explicit for n in before.namelist() if n.endswith(".xml") and n != types)
        root.find('./{*}Default[@Extension="xml"]').set("ContentType", main.get("ContentType"))
        root.remove(main)
        for name in before.namelist():
            after.writestr(name, ET.tostring(root) if name == types else before.read(name))
    return subprocess.call([sys.executable, SCRIPTS/"validate.py", dst, "--original", src])


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        if sys.argv[1:] == ["chart"]:
            fixtures.style(folder)
            sys.exit(subprocess.call([sys.executable, SCRIPTS/"workbook.py", "check", folder/"style.xlsx"]))
        if sys.argv[1:] == ["default-type"]:
            sys.exit(default_type(folder))
        sys.exit("use chart or default-type")
