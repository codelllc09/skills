#!/usr/bin/env python3
"""Render an HTML fragment as a standalone visualization page (runtime CSS/JS inlined).

Usage: render.py <fragment.html> [destination.html] [--title T] [--serve [--port N]] [--check]
Contract: fragment is not a full document; see SKILL.md.
"""
from __future__ import annotations

import argparse
import html
import http.server
import os
import re
import shutil
import subprocess
import sys
import tempfile
from html.parser import HTMLParser
from pathlib import Path

if sys.platform == "win32":
    for _stream in (sys.stdout, sys.stderr):
        if hasattr(_stream, "reconfigure"):
            try:
                _stream.reconfigure(encoding="utf-8")
            except Exception:
                pass

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"
MAX_FRAGMENT_BYTES = 1_000_000
ALLOWED_ORIGINS = {
    "cdn.jsdelivr.net", "unpkg.com", "cdnjs.cloudflare.com", "esm.sh",
    "fonts.googleapis.com", "fonts.gstatic.com", "fonts.bunny.net",
}
CSP = (
    "default-src 'none'; "
    "script-src 'unsafe-inline' 'unsafe-eval' 'wasm-unsafe-eval' "
    "https://cdn.jsdelivr.net https://unpkg.com https://cdnjs.cloudflare.com https://esm.sh; "
    "style-src 'unsafe-inline' https://cdn.jsdelivr.net https://unpkg.com "
    "https://cdnjs.cloudflare.com https://esm.sh https://fonts.googleapis.com; "
    "img-src data: blob: https:; font-src data: https://cdn.jsdelivr.net https://unpkg.com "
    "https://fonts.gstatic.com https://fonts.googleapis.com https://fonts.bunny.net; "
    "connect-src https://cdn.jsdelivr.net https://unpkg.com https://cdnjs.cloudflare.com https://esm.sh; "
    "frame-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'"
)
VOID_TAGS = {
    "area", "base", "br", "col", "embed", "hr", "img", "input", "link",
    "meta", "param", "source", "track", "wbr",
}
INERT_TAGS = {"template", "noscript", "title", "textarea"}
DOC_RE = re.compile(r"<!doctype|<html\b|<head\b|<body\b", re.I)


class FragmentCheck(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.errors: list[str] = []
        self.ids: list[str] = []
        self.scripts: list[dict] = []
        self.external: list[str] = []
        self.stack: list[str] = []
        self.inert = 0

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag in INERT_TAGS:
            self.inert += 1
        if tag in ("html", "head", "body"):
            self.errors.append(f"fragment must not contain <{tag}>")
        if "id" in attributes and attributes["id"]:
            self.ids.append(attributes["id"])
        for attr in ("src", "href"):
            value = (attributes.get(attr) or "").strip()
            if re.match(r"^https?://", value):
                self.external.append(value)
        if tag == "script":
            script = {
                "attrs": attributes,
                "source": "",
                "inert": self.inert > 0,
                "js": (attributes.get("type") or "").strip().lower() in (
                    "", "module", "text/javascript", "application/javascript", "text/ecmascript",
                ),
            }
            self.scripts.append(script)
        if tag not in VOID_TAGS:
            self.stack.append(tag)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID_TAGS and self.stack and self.stack[-1] == tag:
            self.stack.pop()

    def handle_endtag(self, tag):
        if tag in INERT_TAGS and self.inert:
            self.inert -= 1
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i] == tag:
                del self.stack[i:]
                break

    def handle_decl(self, decl):
        if decl.lower().startswith("doctype"):
            self.errors.append("fragment must not contain a doctype")

    def handle_data(self, data):
        if self.stack and self.stack[-1] == "script" and self.scripts:
            self.scripts[-1]["source"] += data


def read_fragment(path: Path) -> str:
    if path.is_symlink() or not path.is_file():
        raise SystemExit(f"fragment must be a regular file: {path}")
    if path.stat().st_size > MAX_FRAGMENT_BYTES:
        raise SystemExit("fragment exceeds 1 MB")
    source = path.read_text(encoding="utf-8")
    if DOC_RE.search(source):
        raise SystemExit("fragment must not contain doctype/html/head/body")
    return source


def check_fragment(source: str) -> tuple[list[str], list[str]]:
    parser = FragmentCheck()
    parser.feed(source)
    parser.close()
    errors = list(parser.errors)
    warnings: list[str] = []
    seen = set()
    for name in parser.ids:
        if name in seen:
            errors.append(f"duplicate id: {name}")
        seen.add(name)
    for origin_url in parser.external:
        host = re.sub(r"^https?://([^/:?#]+).*$", r"\1", origin_url)
        if host not in ALLOWED_ORIGINS:
            errors.append(f"external URL not in CDN allowlist: {origin_url}")
    refs = sorted(set(re.findall(r"getElementById\(\s*['\"]([^'\"]+)['\"]\s*\)", source)))
    for ref in refs:
        if ref not in seen:
            errors.append(f"getElementById references missing id: {ref}")
    if not parser.ids:
        warnings.append("fragment has no id attribute")
    if re.search(r"\b(?:fetch|XMLHttpRequest|WebSocket)\s*\(", source):
        warnings.append("fragment appears to use fetch/XHR/WebSocket (disallowed contract)")
    if not re.search(r"<!doctype|<html\b|<head\b|<body\b", source, re.I):
        pass
    node = shutil.which("node")
    if node:
        with tempfile.TemporaryDirectory(prefix="viz-check-") as tmp:
            for i, script in enumerate(parser.scripts):
                if script["inert"] or not script.get("js", True):
                    continue
                src = script["attrs"].get("src")
                if src or not script["source"].strip():
                    continue
                is_module = (script["attrs"].get("type") or "").strip().lower() == "module"
                suffix = ".mjs" if is_module else ".cjs"
                path = Path(tmp) / f"script-{i}{suffix}"
                path.write_text(script["source"], encoding="utf-8")
                result = subprocess.run([node, "--check", str(path)], capture_output=True, text=True)
                if result.returncode:
                    detail = (result.stderr or result.stdout).strip().splitlines()
                    message = detail[0] if detail else "syntax error"
                    errors.append(f"inline script #{i + 1}: {message}")
    else:
        warnings.append("node not found; skipped inline script syntax check")
    return errors, warnings


def render(source: str, title: str) -> str:
    css = (ASSETS / "runtime.css").read_text(encoding="utf-8")
    js = (ASSETS / "runtime.js").read_text(encoding="utf-8").replace("</script", "<\\/script")
    lang = "zh-CN" if re.search(r"[\u4e00-\u9fff]", source) else "en"
    return f"""<!doctype html>
<html lang="{lang}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="{html.escape(CSP, quote=True)}">
<title>{html.escape(title)}</title>
<style>
{css}
</style></head>
<body>
{source}
<script>
{js}
</script>
</body></html>
"""


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("fragment", type=Path, help="fragment HTML file")
    parser.add_argument("destination", type=Path, nargs="?", help="output standalone HTML file")
    parser.add_argument("--title", help="document title; defaults to first heading or file name")
    parser.add_argument("--serve", action="store_true", help="serve the rendered page locally and open a browser")
    parser.add_argument("--port", type=int, default=0, help="--serve port, 0 picks a free port")
    parser.add_argument("--check", action="store_true", help="validate the fragment offline without rendering")
    args = parser.parse_args()

    source = read_fragment(args.fragment)
    errors, warnings = check_fragment(source)
    for warning in warnings:
        print(f"warning: {warning}", file=sys.stderr)
    if args.check:
        if errors:
            for error in errors:
                print(f"error: {error}", file=sys.stderr)
            return 1
        print(f"OK: {args.fragment}")
        return 0
    if errors:
        for error in errors:
            print(f"error: {error}", file=sys.stderr)
        return 1
    if not args.destination:
        parser.error("destination HTML path is required unless --check is used")
    title = args.title
    if not title:
        match = re.search(r"<h[1-3][^>]*>(.*?)</h[1-3]>", source, re.S)
        title = re.sub(r"<[^>]+>", "", match.group(1)).strip() if match else args.fragment.stem
    out = args.destination
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render(source, title), encoding="utf-8")
    print(f"rendered: {out.resolve()}")
    if not args.serve:
        return 0

    os.chdir(out.parent)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", args.port), http.server.SimpleHTTPRequestHandler)
    url = f"http://127.0.0.1:{server.server_address[1]}/{out.name}"
    print(f"preview: {url}")
    try:
        import webbrowser
        webbrowser.open(url)
    except Exception:
        pass
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
