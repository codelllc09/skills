"""只用本地替身验证 remote-run 的结果、超时和审计契约。"""
import json
import os
import signal
import subprocess
import time
import unittest
from pathlib import Path

from test_remote_run import Base, call, command


class TestResults(Base):
    def result(self, args, rc=0, code=None, *, stdin=None, **env):
        r = call([args[0], "--json", *args[1:]], dict(self.env, **env), stdin)
        self.assertEqual(r.returncode, rc, r.stderr)
        self.assertEqual(r.stderr, "")
        self.assertLessEqual(len(r.stdout.encode()), 256 * 1024)
        result = json.loads(r.stdout)
        self.assertEqual(result["schema_version"], 1)
        self.assertEqual(result["rc"], rc)
        self.assertIs(result["ok"], rc == 0)
        if code:
            self.assertEqual(result["error"]["code"], code)
            self.assertIs(result["error"]["retryable"], False)
        else:
            self.assertIsNone(result["error"])
        return result

    def test_success_and_audit_share_request_id(self):
        ids = set()
        for args in [
            ["exec", "host-a", "-t", "--", "uptime"],
            ["push", "--scp", "host-a", "a", "b"],
            ["pull", "host-a", "a", "b"],
            ["ps", "win", "--", "Get-Date"],
            ["write", "host-b", "/file"],
        ]:
            with self.subTest(cmd=args[0]):
                result = self.result(args, stdin="")
                last = self.audit_lines()[-1]
                for key in ("request_id", "cmd", "host", "ms", "rc", "note", "timeout_s"):
                    self.assertEqual(last[key], result[key])
                self.assertTrue(result["request_id"])
                ids.add(result["request_id"])
                self.assertIsNone(last["error_code"])
                self.assertFalse(result["stdout"]["truncated"])
                self.assertTrue(result["stdout"]["text"])
                self.assertEqual(result["stderr"], {"text": "", "bytes": 0, "truncated": False})
        self.assertEqual(len(ids), 5)
        self.assertEqual(len(self.audit_lines()), 5)

    def test_same_exit_code_different_outcomes(self):
        for rc, args in [(2, ["write", "win", "/x"]), (3, ["exec", "unknown", "--", "x"]),
                         (4, ["exec", "host-a", "-Jjump", "--", "x"])]:
            with self.subTest(rc=rc):
                r = self.result(args, rc, "policy_refused")
                self.assertTrue(r["note"].startswith("refused:"))
                self.assertEqual(self.audit_lines()[-1]["error_code"], "policy_refused")
                self.assertEqual(r["stdout"]["bytes"], 0)
        for rc in (2, 3, 4, 9, 124):
            r = self.result(["exec", "--timeout=10", "host-a", "--", "--rc", str(rc)], rc, "remote_exit")
            self.assertIsNone(r["note"])
            self.assertEqual(self.audit_lines()[-1]["error_code"], "remote_exit")

    def test_client_failures(self):
        for args, rc, code in [
            (["exec", "host-a", "--", "x"], 255, "transport_error"),
            (["write", "host-a", "/x"], 9, "backup_failed"),
            (["push", "host-a", "x", "y"], 23, "transfer_error"),
            (["pull", "--scp", "host-a", "x", "y"], 1, "transfer_error"),
            (["ps", "win", "--", "1"], 1, "powershell_error"),
        ]:
            with self.subTest(cmd=args[0]):
                self.result(args, rc, code, stdin="", REMOTE_TEST_RC=str(rc))
        self.result(["exec", "host-a", "--", "x"], 2, "launch_error",
                    REMOTE_SSH_BIN=str(self.audit.parent / "missing"))

    def test_preflight_errors_are_json_and_not_policy_events(self):
        self.result(["exec", "host-a"], 2, "usage")
        self.result(["ps", "win", "--", "1"], 2, "launch_error", REMOTE_PWSH_BIN="/nope/pwsh")
        self.hosts_manifest.write_text("{broken")
        self.result(["exec", "host-a", "--", "x"], 2, "config_error")
        self.assertEqual(self.audit_lines(), [])

    def test_ps_stdin_nul_is_an_input_error_before_dispatch(self):
        for script in ("Get-Date\x00", "G\x00e\x00t\x00"):
            self.result(["ps", "win", "--", "-"], 2, "input_error", stdin=script)
        self.assertEqual(self.audit_lines(), [])

    def test_host_metadata_only_exposes_registered_aliases(self):
        for name in ("opaque-temp-token", "192.0.2.1", "user@example.invalid"):
            r = self.result(["exec", name, "--", "x"], 3, "policy_refused")
            self.assertEqual(r["host"], "[redacted]")
            self.assertNotIn(name, str(self.audit_lines()))
        r = self.result(["exec", "host-a", "--", "x"])
        self.assertEqual(r["host"], "host-a")

    def test_timeout_validation(self):
        for value in ("0", "-1", "nan", "inf", "1e100", "invalid", ""):
            with self.subTest(value=value):
                self.result(["exec", "--timeout", value, "host-a", "--", "x"], 2, "usage")
        self.result(["exec", "--timeout"], 2, "usage")
        self.result(["exec", "--timeout=1", "--timeout", "2", "host-a", "--", "x"], 2, "usage")
        self.assertEqual(self.audit_lines(), [])

    def test_flags_after_separator_are_passed_through(self):
        args = ["exec", "host-a", "--", "app", "--json", "--timeout", "0"]
        r = call(args, self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("app --json --timeout 0", r.stdout)
        self.assertIsNone(self.audit_lines()[-1]["timeout_s"])
        result = self.result(args)
        self.assertIn("app --json --timeout 0", result["stdout"]["text"])

    def test_allow_once_and_sensitive_fields(self):
        marker = "example-opaque-secret"
        r = self.result(["exec", "--allow-once", "guest", "--", marker])
        self.assertEqual(r["note"], "allow-once")
        self.assertIn(marker, r["stdout"]["text"])
        r = self.result(["exec", "host-a", "-L", "1:2:3", "--", marker], 4, "policy_refused")
        self.assertNotIn(marker, str(r))
        self.result(["ps", "unknown", "--", "-"], 3, "policy_refused", stdin=marker)
        self.result(["ps", "win", "--", "-"], stdin=marker)
        self.result(["write", "host-b", "/" + marker], stdin=marker)
        self.result(["exec", "name:" + marker + "@invalid", "--", "x"], 3, "policy_refused")
        self.assertNotIn(marker, self.audit.read_text(encoding="utf-8"))
        if os.name == "posix":
            self.assertEqual(self.audit.stat().st_mode & 0o077, 0)

    def test_failed_audit_does_not_change_result(self):
        r = call(["exec", "--json", "host-a", "--", "--rc", "7"],
                 dict(self.env, REMOTE_AUDIT=self.tmp.name))
        self.assertEqual(r.returncode, 7)
        self.assertEqual(json.loads(r.stdout)["error"]["code"], "remote_exit")
        self.assertIn("审计写入失败", r.stderr)

    def test_stdin_and_limit_boundary(self):
        for size in (0, 32768, 65536, 65537):
            payload = "A" * size
            r = self.result(["write", "host-a", "/x"], stdin=payload, REMOTE_TEST_MODE="stdin")
            sample = r["stdout"]
            self.assertEqual(sample["bytes"], size)
            self.assertIs(sample["truncated"], size > 65536)
            if size <= 65536:
                self.assertEqual(sample["text"], payload)
        self.assertNotIn("AAAA", str(self.audit_lines()))

    def test_flood_escapes_invalid_bytes_and_both_tails(self):
        r = self.result(["exec", "--timeout", "10", "host-a", "--", "x"], REMOTE_TEST_MODE="flood")
        for key in ("stdout", "stderr"):
            sample = r[key]
            self.assertEqual(sample["bytes"], 1024 * 1024 + 12)
            self.assertTrue(sample["truncated"])
            self.assertTrue(sample["text"].startswith("开头"))
            self.assertTrue(sample["text"].endswith("结尾"))
        self.assertIn("\x00", r["stdout"]["text"])
        self.assertIn("\ufffd", r["stderr"]["text"])

    def test_clipping_does_not_break_unicode(self):
        text = "開" + "三" * 30000 + "結"
        r = self.result(["exec", "host-a", "--", "x"], stdin=text, REMOTE_TEST_MODE="stdin")
        sample = r["stdout"]
        self.assertTrue(sample["truncated"])
        self.assertTrue(sample["text"].startswith("開"))
        self.assertTrue(sample["text"].endswith("結"))
        self.assertNotIn("\ufffd", sample["text"])
        self.assertLessEqual(len(sample["text"].encode()), 65536)

    def test_raw_mode_is_lossless(self):
        payload = b"\x00\xff" * 65536
        r = subprocess.run(command(["exec", "host-a", "--", "x"]), input=payload, timeout=10,
                           env={**os.environ, **self.env, "REMOTE_TEST_MODE": "stdin"},
                           capture_output=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout, payload)

    def test_timeout_is_unknown_without_replay(self):
        r = self.result(["exec", "--timeout", "1", "--allow-once", "guest", "--", "x"],
                        124, "outcome_unknown", REMOTE_TEST_MODE="wait")
        self.assertEqual(r["stdout"]["text"].strip(), "started")
        self.assertEqual(r["stderr"]["text"].strip(), "pending")
        self.assertEqual(r["note"], "allow-once")
        self.assertEqual(r["timeout_s"], 1)
        last, = self.audit_lines()
        self.assertEqual(last["error_code"], "outcome_unknown")
        self.assertEqual(last["request_id"], r["request_id"])
        self.assertEqual(Path(self.env["REMOTE_TEST_TRACE"]).read_text(), "started\n")
        self.assertLess(last["ms"], 9000)

    def test_raw_timeout(self):
        r = call(["push", "--timeout=0.25", "host-a", "x", "y"],
                 dict(self.env, REMOTE_TEST_MODE="wait"))
        self.assertEqual(r.returncode, 124, r.stderr)
        self.assertIn("outcome_unknown", r.stderr)
        self.assertIn(self.audit_lines()[-1]["request_id"], r.stderr)

    def test_timeout_while_client_is_not_reading_write(self):
        r = self.result(["write", "--timeout=0.3", "host-a", "/x"], 124, "outcome_unknown",
                        stdin="X" * (1024 * 1024), REMOTE_TEST_MODE="wait")
        self.assertEqual(r["cmd"], "write")
        self.assertNotIn("XXXX", str(self.audit_lines()))

    @unittest.skipUnless(os.name == "posix", "POSIX process groups")
    def test_timeout_stops_nested_local_client(self):
        import fcntl
        r = self.result(["pull", "--timeout=1", "host-a", "x", "y"], 124, "outcome_unknown",
                        REMOTE_TEST_MODE="parent")
        self.assertEqual(r["stdout"]["text"].strip(), "locked")
        with open(self.env["REMOTE_TEST_TRACE"]) as trace:
            fcntl.flock(trace, fcntl.LOCK_EX | fcntl.LOCK_NB)

    @unittest.skipUnless(os.name == "posix", "POSIX signals")
    def test_external_termination_audited(self):
        trace = Path(self.env["REMOTE_TEST_TRACE"])
        with subprocess.Popen(command(["exec", "--json", "host-a", "--", "x"]),
                              env={**os.environ, **self.env, "REMOTE_TEST_MODE": "wait"},
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
            try:
                deadline = time.monotonic() + 5
                while not trace.exists() and time.monotonic() < deadline:
                    time.sleep(0.01)
                self.assertTrue(trace.exists())
                proc.send_signal(signal.SIGTERM)
                out, err = proc.communicate(timeout=5)
            finally:
                if proc.poll() is None:
                    proc.kill()
        self.assertEqual(proc.returncode, 143, err)
        self.assertEqual(json.loads(out)["error"]["code"], "outcome_unknown")
        self.assertEqual(self.audit_lines()[-1]["rc"], 143)


if __name__ == "__main__":
    unittest.main()
