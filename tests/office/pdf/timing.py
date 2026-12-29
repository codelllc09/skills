"""Optional, offline CLI timings against a local copy of the previous scripts."""
import argparse
from contextlib import chdir
import os
from pathlib import Path
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

from PIL import Image
from pypdf import PdfReader

import samples
from forms_test import SCRIPT, render, write


def measure(baseline, task):
    times = {"base": [], "current": []}
    scripts = [("base", baseline), ("current", SCRIPT)]
    original = Path({"render": "schedule.pdf", "fill": "packet.pdf", "radio": "registration.pdf"}[task])
    data = original.read_bytes()
    reference = None
    for i in range(8):  # One warmup pair, then seven measured pairs.
        for label, script in scripts if i % 2 else reversed(scripts):
            dest = Path(f"{task}-{label}-{i}")
            if task == "render":
                args = [task, original, dest, "--pages", "17", "--dpi", "200"]
            else:
                dest = dest.with_suffix(".pdf")
                args = ["fill", original, f"{task}.json", dest]
            started = perf_counter()
            subprocess.run([sys.executable, "-X", "utf8", script, *args],
                           stdout=subprocess.PIPE, check=True, timeout=45)
            elapsed = 1000 * (perf_counter() - started)
            assert original.read_bytes() == data
            if task == "render":
                png, = dest.iterdir()
                assert png.name == "page-0017.png"
                with Image.open(png) as image:
                    assert image.size == (1000, 600)
                    rgb = image.convert("RGB").tobytes()
                if reference is None:
                    reference = rgb
                assert rgb == reference
            elif task == "radio":
                fields = PdfReader(dest).get_fields()
                assert {k: v["/V"] for k, v in fields.items()} == {
                    "slot": "/PM", "site": "W", "serial": "KEEP-007"}
                image = render(dest).convert("L")
                assert image.getpixel((248, 154)) > 150 and image.getpixel((428, 154)) < 80
            else:
                doc = PdfReader(dest)
                fields = {k: v["/V"] for k, v in doc.get_fields().items()}
                assert len(doc.pages) == 24 and fields.pop("ticket") == "C-305"
                assert list(fields.values()) == ["Hall 1"] * 23
                assert b"C-305" in doc.pages[0]["/Annots"][0].get_object()["/AP"]["/N"].get_data()
            if i:
                times[label].append(elapsed)
    for label, ms in times.items():
        print(f"{task} {label}: n={len(ms)}, median {median(ms):.1f} ms ({min(ms):.1f}–{max(ms):.1f})")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path, help="previous pages.py with its sibling scripts")
    parser.add_argument("--task", choices=("render", "fill", "radio"))
    args = parser.parse_args()
    base = args.baseline.resolve(strict=True)
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
    with TemporaryDirectory() as tmp, chdir(tmp):
        samples.schedule()
        samples.ticket("packet.pdf", pages=24, choices=200)
        samples.registration()
        write("fill.json", {"ticket": "C-305"})
        write("radio.json", {"slot": "/PM"})
        for task in [args.task] if args.task else ("render", "fill", "radio"):
            measure(base, task)
