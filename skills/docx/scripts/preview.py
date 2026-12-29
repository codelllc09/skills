"""Render a single page, a contiguous page range or an entire trusted Word document."""
import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

from lxml import etree as ET
from package_io import check_conversion


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--pages", help="one-based page or inclusive range, e.g. 2 or 4-6")
    args = parser.parse_args()
    start, last = 1, None
    fmt = "pdf:writer_pdf_Export"
    if args.pages is not None:
        m = re.fullmatch(r"([1-9]\d*)(?:-([1-9]\d*))?", args.pages)
        if not m or int(m[2] or m[1]) < int(m[1]):
            raise ValueError("expected a positive page number or an increasing page range")
        start, last = int(m[1]), int(m[2] or m[1])
        fmt += ":"+json.dumps({"PageRange": {"type": "string", "value": args.pages}})
    with ZipFile(args.source) as package:
        check_conversion(package)
    office = shutil.which("libreoffice") or shutil.which("soffice")
    if not office or not shutil.which("pdftoppm"):
        raise ValueError("preview requires LibreOffice and pdftoppm")
    if args.directory.exists():
        raise ValueError("choose a new preview directory")
    with TemporaryDirectory() as work:
        folder = Path(work).resolve()
        subprocess.run([office, "-env:UserInstallation="+(folder/"profile").as_uri(), "--headless",
                        "--convert-to", fmt, "--outdir", str(folder), str(args.source.resolve())],
                       stdout=subprocess.DEVNULL, timeout=120, check=True)
        pdf = folder/(args.source.stem+".pdf")
        if not pdf.is_file():
            raise ValueError("no pages exported; check the input and page range")
        subprocess.run(["pdftoppm", "-scale-to", "1400", "-png", str(pdf), str(folder/"page")],
                       check=True, timeout=180)
        images = sorted(folder.glob("page-*.png"), key=lambda p: int(p.stem.split("-")[-1]))
        if not images or last is not None and len(images) != last-start+1:
            raise ValueError("unexpected page count; verify the requested range")
        args.directory.mkdir(parents=True)
        for i, image in enumerate(images, start):
            shutil.move(str(image), str(args.directory/f"page-{i}.png"))
        print(json.dumps(dict(first=start, pages=len(images))))


if __name__ == "__main__":
    try:
        main()
    except (BadZipFile, KeyError, ValueError, OSError, ET.XMLSyntaxError, subprocess.SubprocessError) as exc:
        raise SystemExit(str(exc)) from None
