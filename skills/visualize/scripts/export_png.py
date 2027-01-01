#!/usr/bin/env python3
"""Export one SVG or a local HTML page to PNG. No remote assets or browser profile required."""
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


def capture_page(page, args, errors):
    """Capture the initial state after layout, including captions and visible controls."""
    width = args.width or 928
    page.set_viewport_size({"width": width, "height": 720})
    page.evaluate("document.fonts.ready")
    page.evaluate("() => new Promise(ok => requestAnimationFrame(() => requestAnimationFrame(ok)))")
    data = page_png(page, width, args.scale, errors)
    args.out.parent.mkdir(parents=True,exist_ok=True)
    args.out.write_bytes(data)


def page_png(page, width, scale, errors):
    """Apply snapshot styles only for the capture, before interactive probes."""
    chrome = page.add_style_tag(content="[data-viz-theme-bar],[data-viz-note-layer],[data-viz-note-panel],[data-viz-annot-overlay],.viz-note-composer,.viz-annot-bar{display:none!important}")
    page.evaluate("document.documentElement.setAttribute('data-viz-snapshot','')")
    try:
        # Snapshot styles can resize chart hosts. Let ResizeObserver redraw before measuring.
        page.evaluate("() => new Promise(ok => requestAnimationFrame(() => requestAnimationFrame(ok)))")
        return _capture_png(page, width, scale, errors)
    finally:
        page.evaluate("document.documentElement.removeAttribute('data-viz-snapshot')")
        chrome.evaluate("style => style.remove()")


def _capture_png(page, width, scale, errors):
    rect = page.evaluate("""() => {
        const body=document.body, root=document.documentElement, box=body.getBoundingClientRect();
        const hasContent=body.innerText.trim() || [...document.querySelectorAll('svg,canvas,img,video')]
            .some(el=>{const r=el.getBoundingClientRect();return r.width>0&&r.height>0});
        const h=Math.max(box.bottom+scrollY,root.scrollHeight>innerHeight?root.scrollHeight:0);
        return {width:root.scrollWidth,height:Math.ceil(h),visible:!!hasContent,
                failure:document.querySelector('.viz-widget-error')?.innerText};
    }""")
    if errors or rect.get("failure"):
        raise SystemExit("PNG page script error: " + (errors or [rect["failure"]])[0][:180])
    if not rect["visible"] or rect["height"]<=0:
        raise SystemExit("PNG page has no visible content")
    if rect["width"] > width+1:
        raise SystemExit("Page overflows horizontally. Pass --page --width with a wider viewport.")
    height=rect["height"]
    check_size(width,height,scale)
    # A clip keeps small charts tight while full_page exposes the bottom of tall ones.
    return page.screenshot(type="png",full_page=True,animations="disabled",timeout=8000,
                           clip={"x":0,"y":0,"width":width,"height":height})


def check_size(width, height, scale):
    w,h=math.ceil(width*scale),math.ceil(height*scale)
    if w*h > 40_000_000 or max(w,h)>16384:
        raise SystemExit("PNG too large. Reduce scale, width or content (max 40 MP, 16384 px per side).")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path, help="diagram HTML input")
    parser.add_argument("out", type=Path, help="PNG output")
    parser.add_argument("scale", nargs="?", type=scale_arg, default=2)
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument("--selector", help="CSS selector of the SVG to rasterize")
    mode.add_argument("--page", action="store_true", help="capture a complete HTML view, including title and visible controls")
    parser.add_argument("--width", type=int, help="page width in CSS pixels from 320 to 2560 (default 928)")
    parser.add_argument("--dark", action="store_true", help="request the dark color scheme")
    args = parser.parse_args()
    if args.width is not None:
        if args.selector or not 320<=args.width<=2560:
            parser.error("--width expects 320 to 2560 for a page, without --selector")
        args.page=True
    if args.out.is_symlink():
        parser.error("output must not be a symlink")
    if args.src.resolve() == args.out.resolve():
        parser.error("input and output must differ")
    url = args.src.resolve(strict=True).as_uri()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        try:
            page = browser.new_page(device_scale_factor=args.scale, reduced_motion="reduce",
                                    color_scheme="dark" if args.dark else "light",
                                    viewport={"width":(args.width or 928) if args.page else 1280,"height":720},
                                    accept_downloads=False, service_workers="block")
            page.route("**/*", lambda r: r.continue_() if r.request.url == url or
                       r.request.url.startswith(("data:", "blob:")) else r.abort())
            page.on("dialog", lambda dialog: dialog.dismiss())
            errors=[]
            page.on("pageerror",lambda e:errors.append(str(e)))
            page.goto(url, wait_until="load",timeout=15000)
            page.evaluate("document.fonts.ready")
            if args.page:
                capture_page(page,args,errors)
                return 0
            choice = page.evaluate("""selector => {
                const list=Array.from(document.querySelectorAll(selector || "svg"));
                const boxes=list.map((el,i)=>{
                    if(!(el instanceof SVGSVGElement)||(!selector&&el.ownerSVGElement))return null;
                    const r=el.getBoundingClientRect(), b=el.viewBox.baseVal;
                    if(!r.width || !r.height || getComputedStyle(el).visibility==="hidden" ||
                       ![b.width,b.height].every(n=>Number.isFinite(n)&&n>0))return null;
                    return {i, width:b.width, height:b.height, area:Math.min(r.width*r.height,b.width*b.height),
                            preferred:Number(el.hasAttribute('data-viz-export'))};
                }).filter(Boolean);
                return boxes.sort((a,b)=>b.preferred-a.preferred||b.area-a.area)[0] || null;
            }""", args.selector)
            if not choice:
                if not args.selector and not page.locator("svg").count():
                    capture_page(page,args,errors)
                    return 0
                raise SystemExit("PNG export requires a visible inline SVG with a nonzero viewBox. Use --page for the full layout.")
            w, h = (math.ceil(choice[k]) for k in ("width", "height"))
            check_size(w,h,args.scale)
            svg = page.locator("css=" + (args.selector or "svg")).nth(choice["i"])
            page.set_viewport_size({"width": max(w+64,1280), "height": max(h+64,720)})
            svg.evaluate("""el => {
                const box = el.viewBox.baseVal;
                for (const [key,value] of Object.entries({width:box.width+'px',height:box.height+'px',
                        'max-width':'none','max-height':'none',flex:'none'}))
                    el.style.setProperty(key,value,'important');
                for (let a=el.parentElement;a;a=a.parentElement)
                    a.style.setProperty('overflow','visible','important');
            }""")
            args.out.parent.mkdir(parents=True, exist_ok=True)
            svg.screenshot(path=str(args.out), type="png", omit_background=True, animations="disabled",timeout=8000)
        finally:
            browser.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
