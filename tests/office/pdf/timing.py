"""Optional offline timings for a single CLI call or a complete editing session."""
import argparse
from contextlib import chdir
import json
import os
from pathlib import Path
from shutil import copytree
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

from PIL import Image
from pypdf import PdfReader

import samples
from forms_test import SCRIPT, check_proof, render, write


def check_ticket(path, value):
    doc = PdfReader(path)
    fields = {k: v["/V"] for k, v in doc.get_fields().items()}
    assert len(doc.pages) == 24 and fields.pop("ticket") == value
    assert list(fields.values()) == ["Hall 1"] * 23
    assert value.encode() in doc.pages[0]["/Annots"][0].get_object()["/AP"]["/N"].get_data()


def measure_session():
    """Compare a new uv environment per command with one per three-command task."""
    script = Path("scripts") / SCRIPT.name
    copytree(SCRIPT.parent, script.parent)
    common = ["--frozen", "--no-build", "--no-python-downloads", "--project", SCRIPT.parents[1],
              "python", "-X", "utf8", script.resolve()]
    env = dict(os.environ, UV_OFFLINE="1")
    for key in ("VIRTUAL_ENV", "PYTHONDONTWRITEBYTECODE", "UV_ISOLATED", "UV_NO_SYNC", "UV_ACTIVE"):
        env.pop(key, None)
    original = Path("packet.pdf").read_bytes()
    runs = {"isolated": [], "session": []}
    for i in range(8):
        for mode in runs if i % 2 else reversed(runs):
            with TemporaryDirectory(prefix="pdf task ") as work:
                env["UV_PROJECT_ENVIRONMENT"] = str(Path(work)/"pdf-env")
                cmd = ["uv", "run", *(["--isolated"] if mode == "isolated" else []), *common]

                def call(*args):
                    return subprocess.run([*cmd, *args], env=env, stdout=subprocess.PIPE,
                                          check=True, timeout=45).stdout

                start = perf_counter()
                info = call("inspect", "packet.pdf", "--pages", "1")
                name, = json.loads(info)["fields"]
                source = Path("packet.pdf")
                for value in ("C-305", "C-306"):
                    dest = Path(work)/(value + ".pdf")
                    call("fill", source, write("change.json", {name: value}), dest)
                    source = dest
                elapsed = 1000 * (perf_counter() - start)
                assert Path("packet.pdf").read_bytes() == original and name == "ticket"
                assert (Path(work)/"pdf-env"/"pyvenv.cfg").exists() == (mode == "session")
                for value in ("C-305", "C-306"):
                    check_ticket(Path(work)/(value + ".pdf"), value)
                if i:
                    runs[mode].append(elapsed)
    report("workflow", runs)


def measure(baseline, task):
    times = {"base": [], "current": []}
    scripts = [("base", baseline), ("current", SCRIPT)]
    original = Path({"render": "schedule.pdf", "radio": "registration.pdf"}.get(task, "packet.pdf"))
    data = original.read_bytes()
    reference = None
    for i in range(8):  # One warmup pair, then seven measured pairs.
        for label, script in scripts if i % 2 else reversed(scripts):
            dest = Path(f"{task}-{label}-{i}")
            if task == "render":
                commands = [[task, original, dest, "--pages", "17", "--dpi", "200"]]
            else:
                proof = dest
                dest = dest.with_suffix(".pdf")
                plan = "radio.json" if task == "radio" else "fill.json"
                commands = [["fill", original, plan, dest]]
                if task == "proof":
                    if label == "base":
                        commands.append(["render", dest, proof, "--pages", "1", "--dpi", "144"])
                    else:
                        commands[0].extend(["--proof", proof, "--dpi", "144"])
            started = perf_counter()
            for args in commands:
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
                check_ticket(dest, "C-305")
                if task == "proof":
                    check_proof(proof, dest, 1)
            if i:
                times[label].append(elapsed)
    report(task, times)


def report(task, times):
    for label, ms in times.items():
        print(f"{task} {label}: n={len(ms)}, median {median(ms):.1f} ms ({min(ms):.1f}–{max(ms):.1f})")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", nargs="?", type=Path, help="previous pages.py with its sibling scripts")
    parser.add_argument("--task", choices=("render", "fill", "radio", "proof", "session"))
    args = parser.parse_args()
    if args.task != "session" and not args.baseline:
        parser.error("provide a baseline pages.py or use --task session")
    base = args.baseline.resolve(strict=True) if args.baseline else None
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
    with TemporaryDirectory() as tmp, chdir(tmp):
        samples.schedule()
        samples.ticket("packet.pdf", pages=24, choices=200)
        samples.registration()
        write("fill.json", {"ticket": "C-305"})
        write("radio.json", {"slot": "/PM"})
        if args.task == "session":
            measure_session()
        else:
            for task in [args.task] if args.task else ("render", "fill", "radio"):
                measure(base, task)
