"""remote-run：原子写入、离线自检、单机探测。所有配置、审计和目标均为临时替身。"""
import json
import os
import shutil
import stat
import subprocess
import unittest
from unittest.mock import patch
from pathlib import Path

from test_remote_run import BIN, Base, call, command


@unittest.skipUnless(os.name == "posix", "requires local POSIX shell to act as remote")
class TestAtomicWrite(Base):
    def setUp(self):
        super().setUp()
        self.root = Path(self.tmp.name)
        self.path = self.root / "config 'a' $(false); test"
        self.bak = Path(str(self.path) + ".bak")
        self.env.update(REMOTE_TEST_MODE="write", REMOTE_TEST_FAULT="")

    def write(self, data, expected=0, fault=""):
        r = subprocess.run(command(["write", "--json", "--timeout", "5", "host-a", str(self.path)]),
                           env={**os.environ, **self.env, "REMOTE_TEST_FAULT": fault}, input=data,
                           capture_output=True, timeout=8)
        self.assertEqual(r.returncode, expected, (r.stderr, r.stdout[:500]))
        result = json.loads(r.stdout)
        self.assertEqual(result["rc"], expected)
        self.assertNotIn(self.path.name, str(self.audit_lines()))
        return result["error"] and result["error"]["code"]

    def test_replace_is_atomic_and_preserves_metadata(self):
        self.path.write_bytes(b"old")
        self.path.chmod(0o640)
        original = self.path.stat()
        self.bak.write_bytes(b"older")
        data = bytes(range(256)) * 512
        with self.path.open("rb") as old_fd:
            self.write(data)
            self.assertEqual(old_fd.read(), b"old")
        self.assertEqual(self.path.read_bytes(), data)
        self.assertEqual(self.bak.read_bytes(), b"old")
        for path in (self.path, self.bak):
            saved = path.stat()
            self.assertEqual((saved.st_uid, saved.st_gid, stat.S_IMODE(saved.st_mode)),
                             (original.st_uid, original.st_gid, 0o640))
        self.assertEqual(list(self.root.glob(".*remote-run.lock")), [])

    def test_short_read_and_same_size_corruption_preserve_both_files(self):
        self.path.write_bytes(b"old")
        self.bak.write_bytes(b"older")
        for fault in ("eof", "corrupt"):
            self.assertEqual(self.write(b"A" * 65536, 12, fault), "integrity_error")
            self.assertEqual(self.path.read_bytes(), b"old")
            self.assertEqual(self.bak.read_bytes(), b"older")
            self.assertEqual(list(self.root.glob(".*remote-run.lock")), [])

    def test_new_file_private_and_incomplete_new_file_absent(self):
        self.write(b"A" * 65536, 12, "eof")
        self.assertFalse(self.path.exists())
        self.assertFalse(self.bak.exists())
        self.write(b"")
        self.assertEqual(self.path.read_bytes(), b"")
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)
        self.assertFalse(self.bak.exists())

    def test_repeated_write_does_not_destroy_backup(self):
        self.path.write_bytes(b"old")
        self.write(b"new")
        inode = self.path.stat().st_ino
        self.write(b"new")
        self.assertEqual(self.bak.read_bytes(), b"old")
        self.assertEqual(self.path.stat().st_ino, inode)

    def test_refuses_linked_or_nonregular_target(self):
        other = self.root / "referent"
        other.write_bytes(b"private")
        self.path.symlink_to(other)
        self.assertEqual(self.write(b"new", 10), "unsafe_target")
        self.assertEqual(other.read_bytes(), b"private")
        self.path.unlink()
        self.path.symlink_to(self.root / "missing")
        self.write(b"new", 10)
        self.assertTrue(self.path.is_symlink())
        self.path.unlink()
        os.link(other, self.path)
        self.write(b"new", 10)
        self.path.unlink()
        self.path.mkdir()
        self.write(b"new", 10)
        self.assertFalse(self.bak.exists())

    def test_backup_refusal_preserves_target_and_referent(self):
        self.path.write_bytes(b"old")
        other = self.root / "private"
        other.write_bytes(b"secret")
        self.bak.symlink_to(other)
        self.assertEqual(self.write(b"new", 9), "backup_failed")
        self.assertEqual(other.read_bytes(), b"secret")
        self.bak.unlink()
        self.bak.mkdir()
        self.write(b"new", 9)
        self.assertEqual(self.path.read_bytes(), b"old")

    def test_comparison_failure_keeps_existing_backup(self):
        self.path.write_bytes(b"original")
        self.bak.write_bytes(b"older")
        inode = self.path.stat().st_ino
        self.env["PATH"] = str(self.root) + os.pathsep + os.environ["PATH"]
        fake = self.root / "cmp"
        for code in (2, 127):
            fake.write_text(f"#!/bin/sh\nexit {code}\n")
            fake.chmod(0o700)
            self.assertEqual(self.write(b"original", 12), "integrity_error")
            self.assertEqual(self.path.stat().st_ino, inode)
            self.assertEqual(self.bak.read_bytes(), b"older")

    def test_backup_symlink_refused_even_for_new_or_unchanged_target(self):
        self.bak.symlink_to(self.root / "other")
        self.write(b"new", 9)
        self.assertFalse(self.path.exists())
        self.path.write_bytes(b"same")
        self.write(b"same", 9)
        self.assertTrue(self.bak.is_symlink())

    def test_lock_contention_never_cleans_another_writer(self):
        lock = self.root / ("." + self.path.name + ".remote-run.lock")
        lock.mkdir()
        (lock / "new").write_bytes(b"other writer")
        self.assertEqual(self.write(b"new", 11), "write_locked")
        self.assertEqual((lock / "new").read_bytes(), b"other writer")
        self.assertFalse(self.path.exists())


class TestDoctor(Base):
    def doctor(self, *args, rc=0, **env):
        before = self.hosts_manifest.read_bytes()
        r = call(["doctor", "--json", *args], dict(self.env, **env))
        self.assertEqual(r.returncode, rc, (r.stdout, r.stderr))
        self.assertEqual(self.hosts_manifest.read_bytes(), before)
        self.assertFalse(self.audit.exists())
        self.assertFalse(Path(self.env["REMOTE_TEST_TRACE"]).exists())
        result = json.loads(r.stdout)
        self.assertEqual(result["ok"], not rc)
        return result["checks"]

    def test_offline_no_programs_invoked(self):
        checks = self.doctor("--compare", str(BIN.parent.parent), REMOTE_TEST_MODE="probe")
        for name in ("ssh", "scp", "rsync", "pwsh", "inventory", "audit", "installation"):
            self.assertEqual(checks[name]["status"], "ok")
        self.assertFalse(self.audit.exists())

    def test_duplicate_and_cross_alias_detection_without_values(self):
        self.hosts_manifest.write_text(json.dumps({"hosts": [
            {"alias": "one", "ssh": "private-name", "access": "private-key"},
            {"alias": "PRIVATE-NAME", "ssh": "two"},
            {"alias": "one", "ssh": None},
        ]}))
        report = self.doctor(rc=1)
        self.assertEqual(report["inventory"]["status"], "error")
        self.assertNotIn("private", str(report).lower())

    def test_bad_inventory_and_missing_dependencies_together(self):
        self.hosts_manifest.write_text("broken")
        missing = str(Path(self.tmp.name) / "missing")
        report = self.doctor(rc=1, REMOTE_SSH_BIN=missing, REMOTE_SCP_BIN=missing,
                             REMOTE_RSYNC_BIN=missing, REMOTE_AUDIT=self.tmp.name)
        for name in ("ssh", "inventory", "transfer", "audit"):
            self.assertEqual(report[name]["status"], "error")

    def test_detects_drift_in_script_and_documentation(self):
        root = Path(self.tmp.name) / "copy"
        shutil.copytree(BIN.parent.parent, root, ignore=shutil.ignore_patterns("tests", "__pycache__"))
        self.doctor("--compare", str(root))
        for path in (root / "SKILL.md", root / "bin" / "remote-run"):
            old = path.read_bytes()
            path.write_bytes(old + b"changed")
            checks = self.doctor("--compare", str(root), rc=1)
            self.assertIn(path.name, checks["installation"]["message"])
            path.write_bytes(old)

    @unittest.skipUnless(os.name == "posix", "symlinks")
    def test_shared_runner_does_not_hide_drift_in_other_files(self):
        root = Path(self.tmp.name) / "other-skill"
        (root / "bin").mkdir(parents=True)
        (root / "bin" / "remote-run").symlink_to(BIN)
        (root / "SKILL.md").write_text("different")
        checks = self.doctor("--compare", str(root), rc=1)
        self.assertIn("SKILL.md", checks["installation"]["message"])

    @unittest.skipUnless(os.name == "posix", "symlinks")
    def test_shared_bin_directory_does_not_hide_documentation_drift(self):
        root = Path(self.tmp.name) / "other-skill"
        root.mkdir()
        (root / "bin").symlink_to(BIN.parent, target_is_directory=True)
        (root / "SKILL.md").write_text("different")
        checks = self.doctor("--compare", str(root), rc=1)
        self.assertIn("SKILL.md", checks["installation"]["message"])

    def test_uncreatable_audit_parent(self):
        path = self.hosts_manifest / "subdir" / "audit"
        self.assertEqual(self.doctor(rc=1, REMOTE_AUDIT=str(path))["audit"]["status"], "error")


REPORT = """remote-run-probe-v1
os=Linux
release=6.1
cpu=8
ram=8589934592
disk=2147483648
shell=bash
rsync=yes
pwsh=no
end-probe
"""


class TestRouting(Base):
    def setUp(self):
        super().setUp()
        self.target = "internal.example.invalid"
        self.hosts_manifest.write_text(json.dumps({"hosts": [{"alias": "friendly", "ssh": self.target}]}))

    def test_all_actions_route_to_the_same_ssh_name(self):
        for args in (["exec", "--", "x"], ["ps", "--", "Get-Date"], ["write", "/x"],
                     ["push", "a", "b"], ["pull", "a", "b"]):
            with self.subTest(cmd=args[0]):
                r = call([args[0], "friendly", *args[1:]], self.env, stdin="")
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertIn(self.target, r.stdout)
                self.assertNotIn("friendly", r.stdout)
                self.assertEqual(self.audit_lines()[-1]["host"], "friendly")

    def test_hidden_connection_name_on_refusal(self):
        for flags in ([], ["--json"]):
            r = call(["exec", *flags, self.target, "-J", "ignored", "--", "x"], self.env)
            self.assertEqual(r.returncode, 4, r.stderr)
            self.assertNotIn(self.target, r.stdout + r.stderr + str(self.audit_lines()))
            self.assertEqual(self.audit_lines()[-1]["host"], "friendly")

    def test_ambiguous_alias_and_unsafe_ssh_do_not_fall_through(self):
        for entries in (
            [{"alias": "friendly", "ssh": "x"}, {"alias": "X", "ssh": "y"}],
            [{"alias": "friendly", "ssh": "-x"}],
        ):
            self.hosts_manifest.write_text(json.dumps({"hosts": entries}))
            r = call(["write", "--allow-once", "--json", "friendly", "/x"], self.env, stdin="new")
            self.assertEqual(json.loads(r.stdout)["error"]["code"], "config_error")
        self.assertEqual(self.audit_lines(), [])

    def test_allow_once_usage_error_not_audited(self):
        r = call(["write", "--allow-once", "--json", "other", "relative"], self.env, stdin="")
        self.assertEqual(json.loads(r.stdout)["error"]["code"], "usage")
        self.assertEqual(self.audit_lines(), [])

    def test_allow_once_cannot_override_case_only_differences(self):
        self.hosts_manifest.write_text(json.dumps({"hosts": [
            {"alias": "win", "ssh": "win-box", "shell": "powershell"},
            {"alias": "local", "ssh": None},
        ]}))
        for host in ("Win", "WIN-BOX", "LOCAL"):
            r = call(["write", "--json", "--allow-once", host, "/file"], self.env, stdin="x")
            self.assertEqual(r.returncode, 3)
            self.assertEqual(json.loads(r.stdout)["error"]["code"], "policy_refused")
            self.assertEqual(self.audit_lines()[-1]["note"], "refused:unregistered")

    def test_allow_once_does_not_reclassify_known_hosts(self):
        self.hosts_manifest.write_text(json.dumps({"hosts": [
            {"alias": "win", "ssh": "win-box", "shell": "powershell"},
            {"alias": "other-win", "ssh": "admin@second", "shell": "powershell"},
            {"alias": "local", "ssh": None},
        ]}))
        for name in ("guest@win-box", "guest@local", "guest@Win", "WIN-BOX.", "second", "guest@SECOND."):
            with self.subTest(name=name):
                r = call(["write", "--json", "--allow-once", name, "/file"], self.env, stdin="x")
                self.assertEqual(r.returncode, 3)
                self.assertEqual(json.loads(r.stdout)["error"]["code"], "policy_refused")
                self.assertEqual(self.audit_lines()[-1]["host"], "[redacted]")
                self.assertNotIn(name, r.stdout + r.stderr + str(self.audit_lines()))
        r = call(["exec", "--allow-once", "guest@new-box", "--", "true"], self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("guest@new-box", r.stdout)
        self.assertNotIn("guest@new-box", str(self.audit_lines()))

    def test_ambiguous_colon_addresses_do_not_reach_transfer_clients(self):
        for invalid in ("example.invalid:2222", "2001:db8::1"):
            self.hosts_manifest.write_text(json.dumps({"hosts": [{"alias": "demo", "ssh": invalid}]}))
            checks = json.loads(call(["doctor", "--json"], self.env).stdout)["checks"]
            self.assertEqual(checks["inventory"]["status"], "error")
            for args in (["push", "demo", "src", "/dest"],
                         ["pull", "--scp", "demo", "/src", "dest"]):
                r = call(args, self.env)
                self.assertEqual(r.returncode, 2, r.stderr)
                self.assertNotIn(invalid, r.stderr)
            self.hosts_manifest.write_text('{"hosts": []}')
            r = call(["push", "--allow-once", invalid, "src", "/dest"], self.env)
            self.assertEqual(r.returncode, 2)
        self.assertFalse(self.audit.exists())

    @unittest.skipUnless(os.name == "posix", "symlinks and FIFOs")
    def test_audit_refuses_special_files_and_does_not_block(self):
        other = self.audit.parent / "unrelated"
        other.write_bytes(b"safe")
        self.audit.symlink_to(other)
        for kind in ("link", "fifo"):
            if kind == "fifo":
                self.audit.unlink()
                os.mkfifo(self.audit)
            r = subprocess.run(command(["exec", "--json", "other", "--", "x"]),
                               env={**os.environ, **self.env}, timeout=3, capture_output=True)
            self.assertEqual(r.returncode, 3, r.stderr)
            self.assertEqual(json.loads(r.stdout)["error"]["code"], "policy_refused")
            self.assertIn("审计写入失败", r.stderr.decode())
            self.assertEqual(other.read_bytes(), b"safe")

    def test_live_probes_require_exact_opt_in_and_host(self):
        import test_powershell_live as live
        for gate, host in [("0", "demo"), ("true", "demo"), ("1", "")]:
            with patch.dict(os.environ, {live.GATE: gate}), patch.object(live, "HOST", host), \
                    patch.object(live, "target_reachable") as reachable:
                with self.assertRaises(unittest.SkipTest):
                    live.LiveBase().setUp()
                reachable.assert_not_called()


class TestProbe(Base):
    def setUp(self):
        super().setUp()
        self.env.update(REMOTE_TEST_MODE="probe", REMOTE_TEST_REPORT=REPORT)
        self.trace = Path(self.env["REMOTE_TEST_TRACE"])

    def probe(self, *args, rc=0, **env):
        before = self.hosts_manifest.read_bytes()
        r = call(["probe", "--json", *args], dict(self.env, **env))
        self.assertEqual(r.returncode, rc, (r.stderr, r.stdout[:500]))
        self.assertEqual(self.hosts_manifest.read_bytes(), before)
        return json.loads(r.stdout)

    def test_one_target_comparison_and_no_manifest_disclosure(self):
        self.hosts_manifest.write_text(json.dumps({"hosts": [
            {"alias": "one", "ssh": "host-a", "cpu": "4", "os": "Linux",
             "ram": "8 GiB", "disk": "see private notes", "shell": "posix",
             "rsync": True, "pwsh": "yes", "note": "private detail"},
            {"alias": "two", "ssh": "host-b"},
        ]}))
        result = self.probe("one")
        self.assertEqual(result["timeout_s"], 30)
        self.assertEqual(result["probe"]["comparison"], {
            "cpu": "different", "os": "match", "release": "unlisted", "ram": "match",
            "disk": "incomparable", "shell": "match", "rsync": "match", "pwsh": "different",
        })
        self.assertEqual(result["probe"]["facts"]["disk"], 2147483648)
        self.assertNotIn("private", str(result))
        trace, = self.trace.read_text().splitlines()
        self.assertIn("host-a", trace)
        self.assertNotIn("host-b", trace)
        self.assertIn("ClearAllForwardings=yes", trace)
        self.assertIn("BatchMode=yes", trace)
        last, = self.audit_lines()
        self.assertEqual(last["cmd"], "probe")
        self.assertEqual(last["request_id"], result["request_id"])
        self.assertNotIn("facts", last)

    def test_text_is_summary_only(self):
        r = call(["probe", "host-b"], self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("ram\t8.00 GiB", r.stdout)
        self.assertNotIn("remote-run-probe", r.stdout)

    def test_psrp_branch_and_timeout_override(self):
        report = REPORT.replace("Linux", "Windows").replace("bash", "powershell").replace("pwsh=no", "pwsh=yes")
        result = self.probe("--timeout", "10", "win", REMOTE_TEST_REPORT=report)
        self.assertEqual(result["timeout_s"], 10)
        self.assertEqual(result["probe"]["facts"]["os"], "Windows")
        trace = self.trace.read_text()
        self.assertIn("Invoke-Command", trace)
        self.assertIn("ClearAllForwardings", trace)
        self.assertIn("Get-CimInstance", trace)
        self.assertNotIn("Set-Content", trace)

    def test_no_implicit_fleet_or_extra_command(self):
        for args in ([], ["host-a", "host-b"], ["host-a", "--", "run"], ["--allow-once", "other"]):
            self.assertEqual(self.probe(*args, rc=2)["error"]["code"], "usage")
        self.assertEqual(self.probe("stranger", rc=3)["error"]["code"], "policy_refused")
        self.assertFalse(self.trace.exists())

    def test_ambiguous_and_invalid_connections_not_dispatched(self):
        for host in ("-option", "alias;other", "a'b"):
            self.hosts_manifest.write_text(json.dumps({"hosts": [{"alias": "a", "ssh": host}]}))
            self.assertEqual(self.probe("a", rc=2)["error"]["code"], "config_error")
        self.hosts_manifest.write_text(json.dumps({"hosts": [
            {"alias": "a", "ssh": "x"}, {"alias": "a", "ssh": "y"}]}))
        self.probe("a", rc=2)
        self.assertFalse(self.trace.exists())

    def test_bad_report_and_ssh_failure_never_echo_raw_output(self):
        for text in ("sensitive-banner", REPORT * 2, REPORT.replace("cpu=8", "cpu=nan"),
                     REPORT.replace("pwsh=no", "secret=token"), "x" * 3000):
            r = self.probe("host-a", rc=1, REMOTE_TEST_REPORT=text)
            self.assertEqual(r["error"]["code"], "probe_error")
            self.assertNotIn("sensitive", str(r))
            self.assertNotIn("token", str(r))
        r = self.probe("host-a", rc=255, REMOTE_TEST_RC="255")
        self.assertEqual(r["error"]["code"], "transport_error")

    def test_probe_timeout_does_not_retry(self):
        r = self.probe("--timeout", "0.3", "host-a", rc=124, REMOTE_TEST_MODE="wait")
        self.assertEqual(r["error"]["code"], "outcome_unknown")
        self.assertEqual(len(self.audit_lines()), 1)


if __name__ == "__main__":
    unittest.main()
