#!/usr/bin/env python3
"""remote-run 单元测试——ssh/rsync 经 REMOTE_*_BIN 替换，零网络。

覆盖 review 发现的接缝缺陷的回归：
- --allow-once 越界剥离与逃生门绕过（P1）
- exit-4 指引命令丢 host（P1）
- 拒绝路径不落审计（P1）
- write 的 POSIX 备份语义与非 POSIX 主机（P1）
- ssh 选项区不可达（P2）与 FWD_RE 误报面（P2）
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

BIN = Path(__file__).resolve().parent.parent / "bin" / "remote-run"
FAKE_SSH = Path(__file__).resolve().parent / "fake-ssh.sh"
FAKE_SSH_PY = Path(__file__).resolve().parent / "fake_ssh.py"


def call(argv, env_extra=None, stdin=None):
    env = dict(os.environ)
    env.update(env_extra or {})
    kwargs = dict(capture_output=True, text=True, env=env, input=stdin)
    if os.name == "nt":
        kwargs.update(encoding="utf-8", errors="replace")
    return subprocess.run([sys.executable, str(BIN), *argv], **kwargs)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.audit = base / "audit.jsonl"
        self.hosts_manifest = base / "hosts.json"
        self.hosts_manifest.write_text(json.dumps({"hosts": [
            {"alias": "host-a", "ssh": "host-a"},
            {"alias": "host-b", "ssh": "host-b"},
            {"alias": "win", "ssh": "win", "shell": "powershell"},
        ]}))
        fake = str(FAKE_SSH)
        if os.name == "nt":
            wrapper = base / "fake-ssh.cmd"
            wrapper.write_text(
                f'@echo off\r\n"{sys.executable}" "{FAKE_SSH_PY}" %*\r\nexit /b %ERRORLEVEL%\r\n',
                encoding="utf-8",
            )
            fake = str(wrapper)
        self.fake = fake
        self.env = {
            "REMOTE_JSON": str(self.hosts_manifest),
            "REMOTE_AUDIT": str(self.audit),
            "REMOTE_SSH_BIN": fake,
            "REMOTE_RSYNC_BIN": fake,
            "REMOTE_PWSH_BIN": fake,
        }

    def tearDown(self):
        self.tmp.cleanup()

    def audit_lines(self):
        if not self.audit.exists():
            return []
        return [json.loads(line) for line in self.audit.read_text(encoding="utf-8").splitlines()]


class TestExec(Base):
    def test_in_registry_exec(self):
        r = call(["exec", "host-a", "--", "uptime"], self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("ClearAllForwardings=yes", r.stdout)  # fake-ssh 回显 argv
        self.assertIn("uptime", r.stdout)
        self.assertEqual(self.audit_lines()[-1]["cmd"], "exec")

    def test_alias_via_ssh_field(self):
        r = call(["exec", "host-b", "--", "true"], self.env)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_not_registered_denied_and_audited(self):
        r = call(["exec", "stranger", "--", "uptime"], self.env)
        self.assertEqual(r.returncode, 3)
        self.assertIn("未登记", r.stderr)
        last = self.audit_lines()[-1]  # P1 回归：拒绝路径必须落审计
        self.assertEqual((last["rc"], last["note"]), (3, "refused:unregistered"))

    def test_allow_once_wrapper_zone_only(self):
        r = call(["exec", "--allow-once", "stranger", "--", "uptime"], self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.audit_lines()[-1]["note"], "allow-once")

    def test_allow_once_in_remote_argv_not_swallowed(self):
        # P1 回归：远程命令自带的 --allow-once 参数必须原样透传
        r = call(["exec", "host-a", "--", "deploy.sh", "--allow-once"], self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("--allow-once", r.stdout)  # fake-ssh 回显里原样保留
        self.assertIn("--allow-once", self.audit_lines()[-1]["argv"])

    def test_allow_once_in_remote_argv_no_gate_bypass(self):
        # P1 回归：陌生主机 + 远程参数里的 --allow-once ≠ 逃生门
        r = call(["exec", "stranger", "--", "foo", "--allow-once"], self.env)
        self.assertEqual(r.returncode, 3)

    def test_forward_rejected_with_host_in_hint(self):
        r = call(["exec", "host-a", "-L", "8080:x:80", "--", "uptime"], self.env)
        self.assertEqual(r.returncode, 4)
        self.assertIn("终端手动执行", r.stderr)
        self.assertIn("host-a", r.stderr)  # P1 回归：指引命令必须含 host

    def test_remote_argv_fwd_not_ssh_fwd(self):
        # remote argv 区的 -L 是远程命令参数（如 git log -L），不构成 ssh 转发
        r = call(["exec", "host-a", "--", "git", "log", "-L", "1,5:f.py"], self.env)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_ssh_opts_fwd_refused_and_audited(self):
        r = call(["exec", "host-a", "-L", "1:2:3", "--", "x"], self.env)
        self.assertEqual(r.returncode, 4)
        last = self.audit_lines()[-1]  # P1 回归：拒绝路径必须落审计
        self.assertEqual(last["note"], "refused:forwarding")

    def test_r2_hint_option_before_host(self):
        # R2-P1A 回归：指引命令选项须在 host 前（ssh 语法）
        r = call(["exec", "host-a", "-L", "1:2:3", "--", "uptime"], self.env)
        hint = [ln for ln in r.stderr.splitlines() if ln.startswith("  ")][0]
        out = hint.split()
        self.assertLess(out.index("-L"), out.index("host-a"))
        self.assertLess(out.index("host-a"), out.index("uptime"))  # host 后是命令

    def test_r2_tunnel_family_refused(self):
        # R2-P1B 回归：-W/-J/-w 隧道等价（ClearAllForwardings 管不到）
        for flag in (["-W", "h:22"], ["-J", "jump"], ["-Jjump"], ["-w", "0:0"]):
            with self.subTest(flag=flag):
                r = call(["exec", "host-a", *flag, "--", "uptime"], self.env)
                self.assertEqual(r.returncode, 4, r.stderr)

    def test_r2_o_forward_neutralization_refused(self):
        # R2-P1B 回归：中和兑底/显式转发的 -o 形态（glued 与分离）
        for opts in (["-oClearAllForwardings=no"], ["-o", "ClearAllForwardings=no"],
                     ["-o", "LocalForward=19999:h:80"], ["-oLocalForward=1:h:2"]):
            with self.subTest(opts=opts):
                r = call(["exec", "host-a", *opts, "--", "uptime"], self.env)
                self.assertEqual(r.returncode, 4, r.stderr)

    def test_r2_o_benign_still_passes(self):
        r = call(["exec", "host-a", "-oLogLevel=DEBUG", "--", "uptime"], self.env)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_r2_exec_audit_includes_ssh_opts(self):
        # R2-P2B 回归：审计行须含 ssh_opts（成功与拒绝路径）
        call(["exec", "host-a", "-p", "2222", "--", "uptime"], self.env)
        self.assertEqual(self.audit_lines()[-1]["ssh_opts"], ["-p", "2222"])
        call(["exec", "host-a", "-L", "1:2:3", "--", "x"], self.env)
        self.assertEqual(self.audit_lines()[-1]["ssh_opts"], ["-L", "1:2:3"])

    def test_r2_hosts_json_shape_guard(self):
        # R2-P2D 回归：合法 JSON 但形状不对 → 2 而非裸 traceback
        for bad in ('[]', '"str"', '{"hosts": "x"}', '{"hosts": [1]}'):
            with self.subTest(bad=bad):
                self.hosts_manifest.write_text(bad)
                r = call(["exec", "host-a", "--", "uptime"], self.env)
                self.assertEqual(r.returncode, 2, r.stderr)
                self.assertNotIn("Traceback", r.stderr)

    def test_fwd_re_tightened(self):
        # P2 回归：-oLogLevel=DEBUG 不是转发
        r = call(["exec", "host-a", "-oLogLevel=DEBUG", "--", "uptime"], self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        # glued 转发仍拒
        r = call(["exec", "host-a", "-L9090:localhost:9090", "--", "sleep", "1"], self.env)
        self.assertEqual(r.returncode, 4)

    def test_ssh_opts_zone_reachable(self):
        # P2 回归：host 与 -- 之间的选项进入 ssh 选项区（位于 host 之前）
        r = call(["exec", "host-a", "-t", "-p", "2222", "--", "tmux", "attach"], self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        out = r.stdout.strip().split()
        self.assertLess(out.index("-t"), out.index("host-a"))
        self.assertLess(out.index("-p"), out.index("host-a"))

    def test_ssh_null_entry_not_registered(self):
        # T5-tc3 F6 回归：ssh:null 条目（本机）不在册 → rc3，与 note 豁免对称
        # （旧实现 alias truthy 即在册，exec 打到 ssh 层 rc255）
        self.hosts_manifest.write_text(json.dumps({"hosts": [
            {"alias": "local", "ssh": None},
            {"alias": "host-a", "ssh": "host-a"},
        ]}))
        r = call(["exec", "local", "--", "hostname"], self.env)
        self.assertEqual(r.returncode, 3, r.stderr)
        self.assertEqual(self.audit_lines()[-1]["note"], "refused:unregistered")
        r = call(["note"], self.env)
        self.assertNotIn("[local", r.stdout)
        self.assertIn("host-a", r.stdout)

    def test_missing_dash_dash(self):
        r = call(["exec", "host-a", "uptime"], self.env)
        self.assertEqual(r.returncode, 2)

    def test_remote_rc_passthrough(self):
        r = call(["exec", "host-a", "--", "--rc", "42"], self.env)
        self.assertEqual(r.returncode, 42)

    def test_corrupt_hosts_json(self):
        self.hosts_manifest.write_text("{broken")
        r = call(["exec", "host-a", "--", "uptime"], self.env)
        self.assertEqual(r.returncode, 2)


class TestWrite(Base):
    def test_backup_then_write_shape(self):
        r = call(["write", "host-a", "/etc/app.conf"], self.env, stdin="new-content")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("if [ -e", r.stdout)  # R2-P2E：存在才备份（新文件免备份）
        self.assertIn("cp -p --", r.stdout)
        self.assertIn("/etc/app.conf.bak", r.stdout)
        self.assertIn("exit 9", r.stdout)  # 备份失败阻断而非静默吞错
        self.assertNotIn("2>/dev/null", r.stdout)  # 不再吞 cp 全部错误
        self.assertIn("cat >", r.stdout)
        # 敌意路径经 shlex.quote
        r2 = call(["write", "host-a", "my file.txt"], self.env, stdin="x")
        self.assertIn("'my file.txt'", r2.stdout)

    def test_r2_posix_shells_whitelisted(self):
        # R2-P2F：dash/ksh/zsh 下 POSIX 语义成立，不误拒
        self.hosts_manifest.write_text(json.dumps({"hosts": [
            {"alias": "host-a", "ssh": "host-a"},
            {"alias": "bsd", "ssh": "bsd", "shell": "ksh"},
        ]}))
        r = call(["write", "bsd", "/etc/x"], self.env, stdin="x")
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_nonposix_shell_refused(self):
        # P1 回归：PowerShell 远端的备份语义无法保证 → fail-closed
        r = call(["write", "win", "C:/x.txt"], self.env, stdin="x")
        self.assertEqual(r.returncode, 2)
        self.assertIn("POSIX", r.stderr)
        self.assertEqual(self.audit_lines()[-1]["note"], "refused:nonposix-shell")

    def test_write_allow_once_visible_flag(self):
        # P2 回归：逃生门是可见 CLI flag（host 前），不是隐藏环境变量
        r = call(["write", "--allow-once", "stranger", "srv/x.conf"], self.env, stdin="x")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.audit_lines()[-1]["note"], "allow-once")

    def test_write_unregistered_refused(self):
        r = call(["write", "stranger", "srv/x.conf"], self.env, stdin="x")
        self.assertEqual(r.returncode, 3)

    def test_legacy_env_hatch_removed(self):
        # REMOTE_WRITE_ALLOW 已删（隐藏后门，P2 回归）
        env = dict(self.env)
        env["REMOTE_WRITE_ALLOW"] = "--allow-once"
        r = call(["write", "stranger", "srv/x.conf"], env, stdin="x")
        self.assertEqual(r.returncode, 3)


class TestPushPull(Base):
    def test_push_target(self):
        r = call(["push", "host-b", "src/", "staging/"], self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("host-b:staging/", r.stdout)

    def test_pull_target(self):
        # pull <host> <remote> <local>：远端源 = host-b:staging/，本地落点 = out/
        # （田修复回归：旧代码按 push 语义解包，把 local 拼进 host: 前缀）
        r = call(["pull", "host-b", "staging/", "out/"], self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("host-b:staging/", r.stdout)
        self.assertNotIn("host-b:out/", r.stdout)

    def test_rsync_uses_clear(self):
        r = call(["push", "host-b", "s", "d"], self.env)
        self.assertIn("ClearAllForwardings=yes", r.stdout)

    def test_unregistered_push_denied_and_audited(self):
        r = call(["push", "stranger", "s", "d"], self.env)
        self.assertEqual(r.returncode, 3)
        self.assertEqual(self.audit_lines()[-1]["note"], "refused:unregistered")

    def test_r2_push_allow_once_audited(self):
        # R2-P2A 回归：push 的逃生门使用必须留痕
        r = call(["push", "--allow-once", "stranger", "s", "d"], self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.audit_lines()[-1]["note"], "allow-once")

    def test_push_scp_channel(self):
        env = dict(self.env, REMOTE_SCP_BIN=self.fake)
        r = call(["push", "--scp", "host-b", "src/", "staging/"], env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("host-b:staging/", r.stdout)
        self.assertIn("-r", r.stdout)          # scp 递归标志
        self.assertNotIn("-e", r.stdout)       # 不得走 rsync 的 -e 形态

    def test_pull_scp_channel(self):
        env = dict(self.env, REMOTE_SCP_BIN=self.fake)
        r = call(["pull", "--scp", "host-b", "staging/", "out/"], env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("host-b:staging/", r.stdout)
        self.assertNotIn("host-b:out/", r.stdout)

    def test_scp_token_in_position_slots_refused(self):
        # T4-F16 回归：--scp/--allow-once 误入位置槽（host 后）→ rc2 用法错不落审计，
        # 不得静默当路径（旧实现 pull host-b --scp x → rc0，通道意图无声丢失）
        for argv in (["pull", "host-b", "--scp", "x"], ["push", "host-b", "s", "--scp"],
                     ["push", "host-b", "--allow-once", "d"]):
            with self.subTest(argv=argv):
                before = len(self.audit_lines())
                r = call(argv, self.env)
                self.assertEqual(r.returncode, 2)
                self.assertIn("host 前", r.stderr)
                self.assertEqual(len(self.audit_lines()), before)  # 用法错不落审计

    def test_scp_flag_rejected_on_exec(self):
        r = call(["exec", "--scp", "host-b", "--", "uptime"], self.env)
        self.assertEqual(r.returncode, 2)

    def test_pull_audit_argv_cli_order(self):
        # R3-P2 回归：pull 审计 argv 须与 CLI 同序 [remote, local]
        # （旧代码 push/pull 分支共用 [local, remote]，pull 行反序无法复原命令行）
        call(["pull", "host-b", "staging/", "out/"], self.env)
        self.assertEqual(self.audit_lines()[-1]["argv"], ["staging/", "out/"])

    def test_push_pull_audit_ssh_opts_uniform_empty_list(self):
        # R3-P3 回归：ssh_opts 统一 []（旧代码 exec=[] 而 push/pull=null 两型并存）
        call(["push", "host-b", "s", "d"], self.env)
        self.assertEqual(self.audit_lines()[-1]["ssh_opts"], [])
        call(["pull", "host-b", "s", "d"], self.env)
        self.assertEqual(self.audit_lines()[-1]["ssh_opts"], [])

    def test_usage_message_no_dup_cmd_name(self):
        # R3-P3 回归：用法文案不得重复子命令名（旧文案 “pull 需要 pull <host> …”）
        r = call(["pull", "host-b"], self.env)
        self.assertEqual(r.returncode, 2)
        self.assertNotIn("pull 需要 pull", r.stderr)

    def test_unknown_subcommand_named(self):
        # R3-P3：未知子命令须点名（旧实现只打 USAGE，arg 被静默忽略）
        r = call(["frobnicate", "host-b"], self.env)
        self.assertEqual(r.returncode, 2)
        self.assertIn("未知子命令: frobnicate", r.stderr)

    def test_push_scp_audited_as_scp_channel(self):
        env = dict(self.env, REMOTE_SCP_BIN=self.fake)
        r = call(["push", "--scp", "host-b", "s", "d"], env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.audit_lines()[-1]["cmd"], "push-scp")
        self.assertEqual(self.audit_lines()[-1]["rc"], 0)


class TestPs(Base):
    def test_ps_in_registry_shape(self):
        r = call(["ps", "host-a", "--", "Get-Date"], self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Invoke-Command -HostName host-a", r.stdout)  # fake 回显
        self.assertIn("-ScriptBlock { Get-Date }", r.stdout)      # scriptblock 原样入内
        self.assertEqual(self.audit_lines()[-1]["cmd"], "ps")
        self.assertEqual(self.audit_lines()[-1]["argv"], ["Get-Date"])

    def test_ps_unregistered_refused_and_audited(self):
        r = call(["ps", "stranger", "--", "1"], self.env)
        self.assertEqual(r.returncode, 3)
        self.assertEqual(self.audit_lines()[-1]["note"], "refused:unregistered")

    def test_ps_allow_once(self):
        r = call(["ps", "--allow-once", "stranger", "--", "1"], self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.audit_lines()[-1]["note"], "allow-once")

    def test_ps_missing_dash_dash(self):
        self.assertEqual(call(["ps", "host-a", "Get-Date"], self.env).returncode, 2)

    def test_ps_empty_script(self):
        self.assertEqual(call(["ps", "host-a", "--"], self.env).returncode, 2)
        self.assertEqual(call(["ps", "host-a", "--", "  "], self.env).returncode, 2)

    def test_ps_script_from_stdin(self):
        script = 'Get-Location\n"x"'
        r = call(["ps", "host-a", "--", "-"], self.env, stdin=script + "\n")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Invoke-Command -HostName host-a", r.stdout)
        self.assertIn('-ScriptBlock { Get-Location', r.stdout)
        self.assertEqual(self.audit_lines()[-1]["argv"], [script])

    def test_ps_empty_stdin(self):
        self.assertEqual(call(["ps", "host-a", "--", "-"], self.env, stdin="  \n").returncode, 2)

    def test_ps_missing_local_pwsh(self):
        env = dict(self.env, REMOTE_PWSH_BIN="/nope/pwsh")
        r = call(["ps", "host-a", "--", "1"], env)
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("pwsh", r.stderr)
        self.assertEqual(self.audit_lines(), [])  # 环境错不落审计


class TestList(Base):
    def test_list_prints_hosts(self):
        r = call(["list"], self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.splitlines(), [
            "host-a\thost-a\tposix\t-",
            "host-b\thost-b\tposix\t-",
            "win\twin\tpowershell\t-",
        ])
        self.assertEqual(self.audit_lines(), [])

    def test_list_four_columns_with_role(self):
        self.hosts_manifest.write_text(json.dumps({"hosts": [
            {"alias": "gpu-1", "ssh": "gpu-1", "shell": "posix", "role": "算力机"},
        ]}))
        r = call(["list"], self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.splitlines(), ["gpu-1\tgpu-1\tposix\t算力机"])

    def test_list_json_is_hosts_array(self):
        r = call(["list", "--json"], self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        data = json.loads(r.stdout)
        self.assertIsInstance(data, list)
        self.assertEqual([h["alias"] for h in data], ["host-a", "host-b", "win"])
        self.assertEqual(data[2]["shell"], "powershell")
        self.assertEqual(self.audit_lines(), [])

    def test_list_null_ssh_marked_local(self):
        self.hosts_manifest.write_text(json.dumps({"hosts": [
            {"alias": "local", "ssh": None},
            {"alias": "host-a", "ssh": "host-a"},
        ]}))
        r = call(["list"], self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("local\t(本机)\tposix\t-", r.stdout.splitlines())

    def test_list_empty_hosts(self):
        self.hosts_manifest.write_text(json.dumps({"hosts": []}))
        r = call(["list"], self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout, "")
        self.assertIn("无条目", r.stderr)
        self.assertEqual(self.audit_lines(), [])

    def test_list_rejects_extra_args(self):
        r = call(["list", "--bogus"], self.env)
        self.assertEqual(r.returncode, 2)
        self.assertEqual(self.audit_lines(), [])

    def test_list_rejects_allow_once(self):
        for argv in (["list", "--allow-once"], ["list", "--allow-once", "--json"]):
            with self.subTest(argv=argv):
                r = call(argv, self.env)
                self.assertEqual(r.returncode, 2)
                self.assertEqual(self.audit_lines(), [])

    def test_list_bad_shape(self):
        self.hosts_manifest.write_text("[]")
        r = call(["list"], self.env)
        self.assertEqual(r.returncode, 2)
        self.assertNotIn("Traceback", r.stderr)

    def test_list_utf8_bom(self):
        self.hosts_manifest.write_bytes(
            b"\xef\xbb\xbf" + json.dumps({"hosts": [{"alias": "h", "ssh": "h"}]}).encode("utf-8"))
        r = call(["list"], self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("h\th\tposix\t-", r.stdout.splitlines())

    def test_list_rejects_non_utf8(self):
        self.hosts_manifest.write_bytes(json.dumps({"hosts": []}).encode("utf-16"))
        r = call(["list"], self.env)
        self.assertEqual(r.returncode, 2)
        self.assertNotIn("Traceback", r.stderr)
        self.assertIn("UTF-8", r.stderr)

    def test_list_nonstring_fields_do_not_traceback(self):
        self.hosts_manifest.write_text(json.dumps({"hosts": [
            {"alias": "h", "ssh": "h", "shell": True, "role": 5},
        ]}))
        r = call(["list"], self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("h\th\tTrue\t5", r.stdout.splitlines())


class TestNote(Base):
    def test_note_lists_remote_hosts_only(self):
        r = call(["note"], self.env)
        self.assertEqual(r.returncode, 0)
        # 真实 hosts.json 已给 host-b 标 shell=powershell，note 不受影响
        self.assertIn("MANDATE remote-ops", r.stdout)


if __name__ == "__main__":
    unittest.main()
