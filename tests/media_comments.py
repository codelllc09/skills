"""Offline checks for the standalone Bilibili comments command."""
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "media-analysis" / "scripts"
sys.path.insert(0, str(SCRIPTS))
import comments


VIDEO = dict(bvid="BV1abcdefghi", aid=123, title="test", stat={"reply": 50}, owner={"mid": 7})
REPLY = dict(oid=123, rpid=12, root=10, parent=11, mid=7, member={"uname": "up"},
             content={"message": "answer"}, ctime=123, like=2)
ROOT = dict(REPLY, rpid=10, root=0, parent=0, mid=8, rcount=4, replies=[REPLY])


class Comments(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.out = self.root / "comments.json"
        self.argv = ["https://www.bilibili.com/video/BV1abcdefghi/?token=private", "--out", str(self.out)]

    def test_preview_and_network_config(self):
        jar = self.root / "jar"
        content = "# Netscape HTTP Cookie File\n.bilibili.com\tTRUE\t/\tTRUE\t0\tfixture_name\tprivate\n"
        jar.write_text(content)
        cfg = self.root / "network.json"
        cfg.write_text(json.dumps(dict(cookiesFile=str(jar), proxy="http://private.invalid")))
        page = dict(page=dict(num=1, count=32, size=20), replies=[ROOT])
        with patch("comments.request_data", side_effect=[VIDEO, page]) as calls, \
                patch("sys.stderr", new_callable=io.StringIO) as errors:
            self.assertEqual(comments.main([*self.argv, "--allow-cookies", "--network-config", str(cfg)]), 0)
            self.assertIn("--cookies", errors.getvalue())
            self.assertNotIn("private", errors.getvalue())
        self.assertEqual(calls.call_count, 2)
        self.assertEqual(calls.call_args_list[0].kwargs, {"bvid": VIDEO["bvid"]})
        self.assertEqual(calls.call_args.kwargs, dict(type=1, oid=123, pn=1, ps=20, sort=2))
        opener = calls.call_args.args[0]
        cookies = next(h for h in opener.handlers if isinstance(h, comments.HTTPCookieProcessor))
        request = comments.Request("https://api.bilibili.com/x/v2/reply")
        cookies.cookiejar.add_cookie_header(request)
        self.assertEqual(request.get_header("Cookie"), "fixture_name=private")
        self.assertEqual(jar.read_text(), content)
        raw = self.out.read_text(encoding="utf-8")
        self.assertNotIn("private", raw)
        doc = json.loads(raw)
        self.assertEqual((doc["comment_count"], doc["reported_count"], doc["fetched_count"], doc["preview_count"]),
                         (50, 32, 1, 1))
        self.assertIn("limited_visibility_possible", doc["checks"])
        preview = doc["comments"][0]["reply_previews"][0]
        self.assertEqual((preview["text"], preview["is_uploader"], preview["parent_id"]), ("answer", True, "11"))

    def test_config_does_not_authorize_cookies(self):
        cfg = self.root / "network.json"
        cfg.write_text(json.dumps(dict(cookiesFile="unused", allowCookies=True, proxy="http://proxy.invalid")))
        page = dict(page=dict(num=1, count=1, size=20), replies=[ROOT])
        with patch("comments.MozillaCookieJar", side_effect=AssertionError("unexpected cookie access")), \
                patch("comments.request_data", side_effect=[VIDEO, page]) as calls:
            with self.assertRaisesRegex(SystemExit, "--allow-cookies"):
                comments.main([*self.argv, "--cookies", "unused"])
            self.assertEqual(comments.main([*self.argv, "--network-config", str(cfg)]), 0)
        handlers = calls.call_args.args[0].handlers
        self.assertFalse(any(isinstance(h, comments.HTTPCookieProcessor) for h in handlers))
        proxy = next(h for h in handlers if isinstance(h, comments.ProxyHandler))
        self.assertEqual(proxy.proxies["https"], "http://proxy.invalid")

    def test_replies_and_empty_page(self):
        page = dict(page=dict(num=2, count=21, size=20), replies=[REPLY])
        with patch("comments.request_data", side_effect=[VIDEO, page]) as calls:
            comments.main(["av123", "--out", str(self.out), "--root", "10", "--page", "2"])
        self.assertEqual(calls.call_args.args[1], "v2/reply/reply")
        self.assertEqual(calls.call_args.kwargs, dict(type=1, oid=123, pn=2, ps=20, root=10))
        doc = json.loads(self.out.read_text(encoding="utf-8"))
        self.assertEqual((doc["root_id"], doc["checks"], doc["preview_count"]), ("10", [], 0))
        other = self.root / "empty.json"
        empty = dict(page=dict(num=0, count=0, size=0), replies=None)
        with patch("comments.request_data", side_effect=[VIDEO, empty]) as calls:
            comments.main(["av123", "--out", str(other), "--newest"])
        self.assertEqual(calls.call_args.kwargs["sort"], 0)
        self.assertIn("limited_visibility_possible", json.loads(other.read_text(encoding="utf-8"))["checks"])

    def test_access_errors_and_mismatched_content(self):
        for code, reason in ((-101, "login"), (12002, "closed"), (-352, "error -352")):
            opener = Mock()
            opener.open.return_value = io.BytesIO(json.dumps(dict(code=code, message="private")).encode())
            with self.assertRaisesRegex(ValueError, reason) as error:
                comments.request_data(opener, "v2/reply")
            self.assertNotIn("private", str(error.exception))
        page = dict(page=dict(num=1, count=1, size=20), replies=[dict(ROOT, oid=456)])
        with patch("comments.request_data", side_effect=[VIDEO, page]), self.assertRaisesRegex(SystemExit, "belong"):
            comments.main(self.argv)
        self.assertFalse(self.out.exists())

    def test_no_network_or_overwrite(self):
        r = subprocess.run([sys.executable, "-BS", SCRIPTS / "run.py", "--offline", "comments", *self.argv],
                           capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("offline", r.stderr)
        with patch("comments.request_data", side_effect=AssertionError("unexpected network")):
            with self.assertRaisesRegex(SystemExit, "expected a Bilibili"):
                comments.main(["https://example.invalid/video/BV1abcdefghi", *self.argv[1:]])
            jar = self.root / "bad-jar"
            jar.write_text("# Netscape HTTP Cookie File\nprivate\n")
            with self.assertRaisesRegex(SystemExit, "Netscape") as err:
                comments.main([*self.argv, "--allow-cookies", "--cookies", str(jar)])
            self.assertNotIn("private", str(err.exception))
            self.out.write_text("keep")
            with self.assertRaisesRegex(SystemExit, "exists"):
                comments.main(self.argv)
            self.assertEqual(self.out.read_text(), "keep")


if __name__ == "__main__":
    unittest.main()
