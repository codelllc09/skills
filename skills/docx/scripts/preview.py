"""Render selected pages or an entire trusted Word document, retaining original page numbers."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

from lxml import etree as ET
from package_io import check_conversion


def page_ranges(spec):
    """Merge overlapping and adjacent intervals without expanding an unchecked range."""
    ranges = []
    for item in spec.split(","):
        match = re.fullmatch(r"([1-9][0-9]*)(?:-([1-9][0-9]*))?", item.strip())
        if not match:
            raise ValueError("expected one-based page numbers or ranges, e.g. 2,4-6,9")
        start, end = int(match[1]), int(match[2] or match[1])
        if end < start or end > 2**31-1:
            raise ValueError("expected an increasing page range within the supported page numbers")
        ranges.append((start, end))
    merged = []
    for start, end in sorted(ranges):
        if merged and start <= merged[-1][1]+1:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--pages", help="one-based pages and inclusive ranges, e.g. 2,4-6,9 (sorted, unique)")
    args = parser.parse_args()
    ranges = page_ranges(args.pages) if args.pages is not None else []
    fmt = "pdf:writer_pdf_Export"
    if ranges:
        value = ",".join(str(a) if a == b else f"{a}-{b}" for a, b in ranges)
        fmt += ":"+json.dumps({"PageRange": {"type": "string", "value": value}})
    with ZipFile(args.source) as package:
        check_conversion(package)
    office = shutil.which("libreoffice") or shutil.which("soffice")
    if not office:
        raise ValueError("preview requires LibreOffice Writer (libreoffice or soffice on PATH)")
    if not shutil.which("pdftoppm"):
        raise ValueError("preview requires pdftoppm from Poppler on PATH")
    if args.directory.exists():
        raise ValueError("choose a new preview directory")
    with TemporaryDirectory() as work:
        folder = Path(work).resolve()
        # Writer on Windows can leave dependency files outside its profile.
        env = dict(os.environ, TMP=work, TEMP=work, TMPDIR=work)
        result = subprocess.run([office, "-env:UserInstallation="+(folder/"profile").as_uri(), "--headless",
                                 "--convert-to", fmt, "--outdir", str(folder), str(args.source.resolve())],
                                env=env, capture_output=True, timeout=120)
        pdf = folder/(args.source.stem+".pdf")
        if result.returncode or not pdf.is_file():
            detail = (result.stderr or result.stdout).decode(errors="replace").strip()
            raise ValueError("no PDF exported; check LibreOffice Writer (Impress alone cannot read DOCX), "
                             "the input and the requested pages. "+detail[-500:])
        subprocess.run(["pdftoppm", "-scale-to", "1400", "-png", str(pdf), str(folder/"page")],
                       env=env, check=True, timeout=180)
        images = sorted(folder.glob("page-*.png"), key=lambda p: int(p.stem.split("-")[-1]))
        if not images or ranges and len(images) != sum(b-a+1 for a, b in ranges):
            raise ValueError("unexpected page count; verify the requested range")
        numbers = [n for a, b in ranges for n in range(a, b+1)] if ranges else list(range(1, len(images)+1))
        args.directory.mkdir(parents=True)
        for n, image in zip(numbers, images, strict=True):
            shutil.move(str(image), str(args.directory/f"page-{n}.png"))
        print(json.dumps(dict(first=numbers[0], pages=len(images), numbers=numbers)))


if __name__ == "__main__":
    try:
        main()
    except (BadZipFile, KeyError, ValueError, OSError, ET.XMLSyntaxError, subprocess.SubprocessError) as exc:
        raise SystemExit(str(exc)) from None
