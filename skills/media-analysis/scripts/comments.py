"""Read one page of Bilibili video comments or replies without downloading media."""
import argparse
from http.client import HTTPException
from http.cookiejar import MozillaCookieJar
import json
from pathlib import Path
import re
import sys
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPCookieProcessor, HTTPRedirectHandler, ProxyHandler, Request, build_opener
import warnings

from acquire import load_network_config, network_options
from media_io import protect, save_json


def video_query(source):
    url = urlsplit(source)
    if url.scheme in ("https", "http") and url.hostname in ("www.bilibili.com", "m.bilibili.com", "bilibili.com"):
        source = url.path.removeprefix("/video/").rstrip("/")
    if re.fullmatch(r"BV[A-Za-z0-9]{10}", source):
        return {"bvid": source}
    if re.fullmatch(r"av[1-9][0-9]*", source):
        return {"aid": int(source[2:])}
    raise ValueError("expected a Bilibili /video/ URL, BV id or av id")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def client(args):
    handlers = [NoRedirect()]
    if args.proxy:
        if urlsplit(args.proxy).scheme not in ("http", "https"):
            raise ValueError("comments requires an HTTP(S) proxy URL")
        handlers.append(ProxyHandler({"https": args.proxy}))
    if args.cookies:
        jar = MozillaCookieJar()
        try:
            # Invalid Netscape lines can appear verbatim in cookiejar warnings and exceptions.
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                jar.load(args.cookies, ignore_discard=True, ignore_expires=True)
        except (OSError, ValueError):
            raise ValueError("cannot load Netscape cookie file") from None
        for cookie in jar:
            if cookie.expires == 0:  # browser exports use 0 for session cookies
                cookie.expires = None
        jar.clear_expired_cookies()
        handlers.append(HTTPCookieProcessor(jar))
    return build_opener(*handlers)


def request_data(opener, endpoint, **params):
    url = f"https://api.bilibili.com/x/{endpoint}?{urlencode(params)}"
    request = Request(url, headers={"Referer": "https://www.bilibili.com/", "User-Agent": "media-analysis/1.0"})
    try:
        with opener.open(request, timeout=15) as response:
            raw = response.read(4 * 1024 * 1024 + 1)
    except HTTPError as exc:
        raise ValueError(f"Bilibili {endpoint} returned HTTP {exc.code}") from None
    except (HTTPException, OSError, ValueError):
        raise ValueError("Bilibili request failed, check network and proxy") from None
    if len(raw) > 4 * 1024 * 1024:
        raise ValueError("Bilibili response exceeds 4 MiB")
    doc = json.loads(raw)
    code = doc.get("code") if isinstance(doc, dict) else None
    if type(code) is not int:
        raise ValueError("invalid Bilibili response")
    if code == -101:
        raise ValueError("Bilibili requires login. Only with explicit user permission in this conversation, "
                         "use --allow-cookies with --cookies FILE or --network-config FILE")
    if code == 12002:
        raise ValueError("Bilibili comments are closed")
    if code:
        raise ValueError(f"Bilibili API error {code}")
    if not isinstance(doc.get("data"), dict):
        raise ValueError("missing Bilibili data")
    return doc["data"]


def comment(row, aid, owner, root=None):
    if int(row["oid"]) != aid or int(row["root"]) != (root or 0):
        raise ValueError("comment does not belong to the requested video or thread")
    return dict(id=str(row["rpid"]), parent_id=str(row["parent"]) if int(row["parent"]) else None,
                author=row["member"]["uname"], is_uploader=str(row["mid"]) == str(owner),
                text=row["content"]["message"], timestamp=row["ctime"], likes=row["like"],
                reply_count=row.get("rcount"))


def collect(args):
    query = video_query(args.source)
    opener = client(args)
    video = request_data(opener, "web-interface/view", **query)
    if any(video[key] != value for key, value in query.items()):
        raise ValueError("Bilibili returned a different video")
    aid, owner = video["aid"], video["owner"]["mid"]
    params = dict(type=1, oid=aid, pn=args.page, ps=20)
    sort = None if args.root else (0 if args.newest else 2)
    if args.root:
        data = request_data(opener, "v2/reply/reply", root=args.root, **params)
    else:
        data = request_data(opener, "v2/reply", sort=sort, **params)
    page = data["page"]
    rows = data["replies"] or []
    if page["num"] != args.page and rows:
        raise ValueError("unexpected Bilibili page number")
    comments = []
    previews = 0
    for row in rows:
        item = comment(row, aid, owner, args.root)
        if not args.root:
            item["reply_previews"] = [comment(child, aid, owner, int(row["rpid"]))
                                      for child in row.get("replies") or []]
            previews += len(item["reply_previews"])
        comments.append(item)
    # A zeroed page or a short first page can be an anonymous preview even with code=0.
    checks = []
    if (page["num"] != args.page or not page["size"]
            or (args.page == 1 and len(rows) < min(page["size"], page["count"]))):
        checks.append("limited_visibility_possible")
    return dict(kind="comments", platform="bilibili", bvid=video["bvid"], aid=str(aid), title=video["title"],
                comment_count=video["stat"]["reply"], root_id=str(args.root) if args.root else None,
                page=args.page, sort=sort, reported_count=page["count"],
                fetched_count=len(comments), preview_count=previews,
                checks=checks, comments=comments)


def main(argv=None, *, offline=False):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", help="Bilibili video URL, BV id or av id")
    parser.add_argument("--out", required=True, type=Path, help="new JSON file")
    parser.add_argument("--page", type=int, default=1)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--root", type=int, help="fetch a page of replies to this top-level comment id")
    mode.add_argument("--newest", action="store_true", help="request time order instead of the default ranking")
    network_options(parser)
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args(argv)
    if offline or args.offline:
        parser.error("comments requires network access, unavailable in offline mode")
    if args.page < 1 or (args.root is not None and args.root < 1):
        parser.error("--page and --root must be positive")
    try:
        load_network_config(args)
        protect([args.cookies, args.network_config], [args.out])
        if args.out.exists() or args.out.is_symlink():
            raise ValueError("output exists, choose a new file")
        result = collect(args)
        save_json(args.out, result, exclusive=True)
    except (KeyError, TypeError, AttributeError, json.JSONDecodeError):
        sys.exit("comments: invalid JSON or unexpected response structure")
    except (OSError, ValueError) as exc:
        sys.exit(f"comments: {exc}")
    if result["checks"]:
        print("Visibility may be limited. Using --cookies requires explicit user permission in this conversation.",
              file=sys.stderr)
    print(f"fetched={result['fetched_count']} reply_previews={result['preview_count']} out={args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
