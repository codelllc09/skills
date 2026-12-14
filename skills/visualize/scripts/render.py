#!/usr/bin/env python3
"""render.py — 把交互 fragment 包装成独立 HTML 页（sandbox iframe），可选起本地服务预览。

用法: render.py <fragment.html> <out.html> [--serve [--port N]]
fragment 契约见 references/interactive.md 与 lanes/interactive.md：无 doctype/html/head/body，根元素唯一 id。
"""
import argparse
import html
import http.server
import os
import re
import sys
import webbrowser
from pathlib import Path

if sys.platform == "win32":
    for _stream in (sys.stdout, sys.stderr):
        if hasattr(_stream, "reconfigure"):
            try:
                _stream.reconfigure(encoding="utf-8")
            except Exception:
                pass

TOKENS = ("--bg:#f7f7f5;--surface:#ffffff;--ink:#1f2328;--ink-2:#59636e;--line:#d9dce0;"
          "--accent:#0969da;--accent-2:#bf8700;--ok:#1a7f37;--warn:#9a6700;--err:#cf222e")
CSP = ("default-src 'none'; script-src 'unsafe-inline' https://cdn.jsdelivr.net https://unpkg.com; "
       "style-src 'unsafe-inline' https://cdn.jsdelivr.net https://unpkg.com; img-src data: https:; "
       "font-src https://cdn.jsdelivr.net https://unpkg.com; connect-src https://cdn.jsdelivr.net https://unpkg.com")
PAGE = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="{csp}"><title>{title}</title>
<style>:root{{{tokens}}}html,body{{margin:0;height:100%;background:var(--bg);color:var(--ink);
font-family:"Open Sans","Noto Sans CJK SC",system-ui,sans-serif}}
iframe{{display:block;width:calc(100% - 2rem);height:calc(100vh - 2rem);margin:1rem auto;
border:1px solid var(--line);border-radius:8px;background:var(--surface)}}</style></head>
<body><iframe sandbox="allow-scripts" srcdoc="{doc}"></iframe></body></html>"""


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("fragment", type=Path, help="fragment 文件")
    ap.add_argument("out", type=Path, help="输出的独立 HTML")
    ap.add_argument("--serve", action="store_true", help="起本地静态服务并打开浏览器（Ctrl+C 结束）")
    ap.add_argument("--port", type=int, default=0, help="--serve 端口，0 为随机")
    a = ap.parse_args()

    src = a.fragment.read_text(encoding="utf-8")
    if len(src.encode("utf-8")) > 1_000_000:
        sys.exit("fragment 超过 1 MB")
    if re.search(r"<!doctype|<html\b|<head\b|<body\b", src, re.I):
        sys.exit("fragment 不得含 doctype/html/head/body")
    m = re.search(r"<h[1-3][^>]*>(.*?)</h[1-3]>", src, re.S)
    title = re.sub(r"<[^>]+>", "", m.group(1)).strip() if m else a.fragment.stem

    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(PAGE.format(csp=CSP, tokens=TOKENS, title=html.escape(title),
                                 doc=html.escape(src, quote=True)), encoding="utf-8")
    print(f"渲染页: {a.out.resolve()}")
    if not a.serve:
        return 0

    os.chdir(a.out.parent)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", a.port), http.server.SimpleHTTPRequestHandler)
    url = f"http://127.0.0.1:{srv.server_address[1]}/{a.out.name}"
    print(f"预览: {url}")
    webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
