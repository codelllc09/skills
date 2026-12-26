#!/usr/bin/env python3
"""Smoke-check a rendered visualization page in headless Chromium.

Checks console/page errors, horizontal overflow at 360px, non-empty content,
and light/dark rendering. Requires Playwright (see run.py setup).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

VIEWS = (
    (1280, 900, "light"),
    (360, 800, "light"),
    (1280, 900, "dark"),
)


def check_view(browser, path: Path, width: int, height: int, scheme: str):
    context = browser.new_context(viewport={"width": width, "height": height}, color_scheme=scheme)
    page = context.new_page()
    errors: list[str] = []
    page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
    page.on("console", lambda m: errors.append(f"console error: {m.text}") if m.type == "error" else None)
    page.goto(path.resolve().as_uri(), wait_until="load", timeout=45_000)
    page.wait_for_timeout(900)
    metrics = page.evaluate(
        """() => ({
          scrollWidth: document.documentElement.scrollWidth,
          innerWidth: window.innerWidth,
          scrollHeight: document.documentElement.scrollHeight,
          textLength: (document.body.innerText || "").trim().length,
          canvases: document.querySelectorAll("canvas").length,
          svgs: document.querySelectorAll("svg").length,
          controls: document.querySelectorAll("button, select, input").length,
        })"""
    )
    context.close()
    return errors, metrics


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("html", type=Path, help="rendered standalone HTML file")
    args = parser.parse_args()
    if not args.html.is_file():
        print(f"error: file not found: {args.html}", file=sys.stderr)
        return 2
    failures: list[str] = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        try:
            for width, height, scheme in VIEWS:
                errors, metrics = check_view(browser, args.html, width, height, scheme)
                label = f"{scheme} {width}x{height}"
                print(
                    f"{label}: height={metrics['scrollHeight']}px "
                    f"text={metrics['textLength']} canvas={metrics['canvases']} "
                    f"svg={metrics['svgs']} controls={metrics['controls']}"
                )
                for error in errors:
                    failures.append(f"[{label}] {error}")
                if metrics["scrollWidth"] > metrics["innerWidth"] + 1:
                    failures.append(
                        f"[{label}] horizontal overflow: scrollWidth={metrics['scrollWidth']} > {metrics['innerWidth']}"
                    )
                if metrics["textLength"] < 10:
                    failures.append(f"[{label}] page content looks empty")
                if metrics["canvases"] == 0 and metrics["svgs"] == 0 and metrics["textLength"] < 200:
                    failures.append(f"[{label}] no chart or substantive content found")
        finally:
            browser.close()
    if failures:
        for failure in failures:
            print(f"FAIL {failure}", file=sys.stderr)
        return 1
    print(f"OK: {args.html}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
