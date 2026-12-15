#!/usr/bin/env python3
"""Rasterize the first inline SVG in a static diagram HTML file with Playwright."""
from __future__ import annotations

import argparse
import math
from pathlib import Path

from playwright.sync_api import sync_playwright


def scale_arg(value: str) -> float:
    try:
        scale = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("scale must be a number") from exc
    if not math.isfinite(scale) or not 1 <= scale <= 4:
        raise argparse.ArgumentTypeError("scale must be between 1 and 4")
    return scale


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path, help="diagram HTML input")
    parser.add_argument("out", type=Path, help="PNG output")
    parser.add_argument("scale", nargs="?", type=scale_arg, default=2)
    args = parser.parse_args()

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        try:
            page = browser.new_page(device_scale_factor=args.scale)
            page.goto(args.src.resolve().as_uri(), wait_until="domcontentloaded")
            page.evaluate("document.fonts.ready")
            if page.locator("svg").count() == 0:
                raise SystemExit("PNG export requires an inline SVG")
            svg = page.locator("svg").first
            svg.evaluate(
                """el => {
                    const box = el.viewBox.baseVal;
                    if (![box.width, box.height].every(n => Number.isFinite(n) && n > 0))
                        throw new Error('PNG export requires an inline SVG with a nonzero viewBox');
                    el.style.setProperty('width', box.width + 'px', 'important');
                    el.style.setProperty('height', box.height + 'px', 'important');
                    for (let a = el.parentElement; a; a = a.parentElement)
                        a.style.setProperty('overflow', 'visible', 'important');
                }"""
            )
            args.out.parent.mkdir(parents=True, exist_ok=True)
            svg.screenshot(path=str(args.out), omit_background=True)
        finally:
            browser.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
