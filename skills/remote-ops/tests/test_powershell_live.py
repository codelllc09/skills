#!/usr/bin/env python3
"""remote-ops skill PowerShell 主机 live 探针——固化 docs/powershell-hosts.md 的现行断言。

默认不跑（要打真机）。opt-in——真机名与 staging 目录由 env 注入，不入库：
    REMOTE_OPS_LIVE=1 REMOTE_OPS_LIVE_HOST=<真机别名> \
    REMOTE_OPS_LIVE_STAGING_MSYS=<MSYS 路径> REMOTE_OPS_LIVE_STAGING_WIN=<Win 路径> \
    python3 test_powershell_live.py

覆盖：PSRP 车道（对象保真/中文免头/rc 语义）、ssh 兼容层三形态（GBK 解码/
rc 尾缀/判错盲区/push+-File）、传输（嵌套目录/中文空格名往返）、计划任务
长驻法（main *> + cwd）。退役法则（引号法则/编码矩阵/特殊字符表等）的
探针已随文档瘦身删除，见 git 历史。

纪律：全部探针无害（只读或自清理）；远端产物一律 D:/project-a 下 pi-live-*
前缀，计划任务/文件 tearDown 全清；多语句走 push 脚本 + pwsh -File，
不走被安全网拦的 EncodedCommand。
"""
import functools
import hashlib
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

BIN = Path(__file__).resolve().parent.parent / "bin" / "remote-run"
HOST = os.environ.get("REMOTE_OPS_LIVE_HOST", "").strip()
MSYS_STAGING = os.environ.get("REMOTE_OPS_LIVE_STAGING_MSYS", "/d/project-a")  # rsync 通道路径形态
WIN_STAGING = os.environ.get("REMOTE_OPS_LIVE_STAGING_WIN", "D:/project-a")   # pwsh -File / Remove-Item 路径形态

TAG = f"pi-live-{os.getpid()}"
GATE = "REMOTE_OPS_LIVE"


def run(argv, stdin=None, timeout=120):
    # 剥掉 REMOTE_* 覆盖：单测替身变量（REMOTE_SSH_BIN 等）不得漏进真机通道
    env = {k: v for k, v in os.environ.items() if not k.startswith("REMOTE_")}
    return subprocess.run([sys.executable, str(BIN), *argv],
                          capture_output=True, env=env, timeout=timeout,
                          input=stdin)


def dec(data):
    """远端字节 → 文本：pwsh 输出 UTF-8，PS5.1 输出 GBK；顺带去 CR。"""
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("gbk", "replace")


@functools.lru_cache(maxsize=None)
def target_reachable():
    r = run(["exec", HOST, "--", "hostname"])
    return r.returncode == 0


class LiveBase(unittest.TestCase):
    def setUp(self):
        if os.environ.get(GATE) != "1" or not HOST:
            self.skipTest(f"live 探针需 {GATE}=1 和 REMOTE_OPS_LIVE_HOST")
        if not target_reachable():
            self.skipTest("指定主机不可达")

    def xexec(self, *argv, stdin=None):
        r = run(["exec", HOST, "--", *argv], stdin=stdin)
        return r.returncode, dec(r.stdout).replace("\r", ""), dec(r.stderr).replace("\r", "")

    def xexec_ps(self, script):
        """PSRP 车道（remote-run ps）：去 ANSI 后回三元组。"""
        r = run(["ps", HOST, "--", script])
        out = re.sub(r"\x1b\[[0-9;]*m", "", dec(r.stdout))
        err = re.sub(r"\x1b\[[0-9;]*m", "", dec(r.stderr))
        return r.returncode, out.replace("\r", ""), err.replace("\r", "")

    def xpush(self, local, remote):
        return run(["push", HOST, str(local), remote])

    def push_script(self, name, body):
        """本地写 ps1 → push 到 staging。返回本地路径；清理挂 addCleanup。"""
        local = Path(tempfile.mkdtemp(prefix=TAG)) / name
        local.write_text(body, encoding="utf-8")
        r = self.xpush(local, f"{MSYS_STAGING}/{name}")
        self.assertEqual(r.returncode, 0, dec(r.stderr))
        return local

    def push_bytes(self, name, data):
        """字节级变体（如 UTF-8 BOM 脚本）。返回本地路径；清理挂 addCleanup。"""
        self.addCleanup(self.clean_remote, name)
        local = Path(tempfile.mkdtemp(prefix=TAG)) / name
        local.write_bytes(data)
        r = self.xpush(local, f"{MSYS_STAGING}/{name}")
        self.assertEqual(r.returncode, 0, dec(r.stderr))
        return local

    def clean_remote(self, *patterns):
        # 参数必须无空格：确切 ASCII 名或唯一前缀 glob（含空格/中文路径请走脚本 -File）。
        # 不套引号：外包 pwsh 的引号参数经 Win32 argv 两跳往返必裂（见文档引号法则）
        rc, out, err = self.xexec(
            "pwsh", "-NoProfile", "-Command", "Remove-Item",
            *[f"{WIN_STAGING}/{p}" for p in patterns])
        # 清理失败不静默：测试自己先炸
        self.assertEqual(rc, 0, f"清理失败 {patterns}: {err or out}")


class TestRoute1(LiveBase):
    def test_gbk_crlf_decoding(self):
        # 文档：PS5.1 输出 GBK；直接 utf-8 解码必炸，fallback gbk 后表头可读
        rc, out, err = self.xexec("tasklist")
        self.assertEqual(rc, 0, err)
        self.assertIn("映像名称", out)
        self.assertIn(".exe", out)

class TestScriptRoute(LiveBase):
    def test_file_exit_code_tail_passthrough(self):
        # T4 压缩律延伸：-File 脚本 exit 5 → rc=1（被压）；
        # argv 尾 '; exit $LASTEXITCODE' → rc=5（外层末语句求值透传）
        name = f"{TAG}-exit5.ps1"
        self.addCleanup(self.clean_remote, name)
        self.push_script(name, "exit 5\n")
        rc, out, err = self.xexec("pwsh", "-NoProfile", "-File", f"{WIN_STAGING}\\{name}")
        self.assertEqual(rc, 1)
        # bash 形态 '; exit $LASTEXITCODE' 经 bash 消化引号后，远端收到的是
        # 裸 token ; exit $LASTEXITCODE（subprocess 无 bash，直接给后置两元素）
        rc, out, err = self.xexec("pwsh", "-NoProfile", "-File",
                                  f"{WIN_STAGING}\\{name}", ";", "exit $LASTEXITCODE")
        self.assertEqual(rc, 5)

    def test_file_cmdlet_failure_not_in_rc(self):
        # T4：-File 连末语句 cmdlet 失败都不进 rc（rc=0）——判错只能靠
        # 显式 exit/throw/stderr 文本；若 rc 变非 0 → 行为修复，更新文档
        name = f"{TAG}-fail.ps1"
        self.addCleanup(self.clean_remote, name)
        self.push_script(name, 'Get-Item -LiteralPath "D:\\project-a\\pi-live-不存在"\n')
        rc, out, err = self.xexec("pwsh", "-NoProfile", "-File", f"{WIN_STAGING}\\{name}")
        self.assertEqual(rc, 0)
        self.assertTrue(err.strip())   # stderr 有 ConciseView 错误块（判错靠它）

    def test_push_nested_remote_dir_needs_parents(self):
        # R3 传输：rsync 只自动建"最后一级"目录，多级父目录 rc=3 不自动建
        # （若改为自动建 → rc=0，此测试失败提示更新文档传输节）
        local = Path(tempfile.mkdtemp(prefix=TAG)) / "seed.txt"
        local.write_text("x")
        self.addCleanup(self.clean_remote, "pi-live-x*")
        r = run(["push", HOST, str(local), f"{MSYS_STAGING}/pi-live-x/y/z.txt"])
        self.assertEqual(r.returncode, 3)

    def test_push_pwsh_file_full_fidelity(self):
        # 文档路线 2 正道：push + pwsh -File，管道/中文/属性计算全保真
        name = f"{TAG}.ps1"
        sentinel = "中文输出：live-probe 编码正常"
        self.addCleanup(self.clean_remote, name)
        self.push_script(name, (
            "[Console]::OutputEncoding=[System.Text.Encoding]::UTF8\n"
            "Get-Process | Sort-Object CPU -Descending | Select-Object -First 2 Name,Id\n"
            f'"{sentinel}"\n'
            "(Get-Command pwsh).Source\n"))
        rc, out, err = self.xexec("pwsh", "-NoProfile", "-File",
                                  f"{WIN_STAGING}\\{name}")
        self.assertEqual(rc, 0, err)
        self.assertIn(sentinel, out)      # 中文行无损
        self.assertIn("pwsh.exe", out.lower())  # (Get-Command pwsh).Source 有输出

    def test_push_pull_roundtrip_chinese_space_name(self):
        # 文档：rsync 通道 + 内置 --protect-args，中文/空格文件名可用
        fname = f"{TAG} 测试 file.txt"
        content = f"roundtrip {time.time()}\n".encode()
        tmp = Path(tempfile.mkdtemp(prefix=TAG))
        src, dst = tmp / fname, tmp / f"back {fname}"
        src.write_bytes(content)
        self.addCleanup(self.clean_remote, f"{TAG}*.txt")  # glob 兕底：远端名含空格不能直传
        self.addCleanup(lambda: dst.unlink(missing_ok=True))
        r = self.xpush(src, f"{MSYS_STAGING}/{fname}")
        self.assertEqual(r.returncode, 0, dec(r.stderr))
        r = run(["pull", HOST, f"{MSYS_STAGING}/{fname}", str(dst)])
        self.assertEqual(r.returncode, 0, dec(r.stderr))
        self.assertEqual(hashlib.md5(dst.read_bytes()).hexdigest(),
                         hashlib.md5(content).hexdigest())


class TestPsLane(LiveBase):
    """PSRP-over-SSH 车道（remote-run ps）：需目标侧 sshd_config 已配 powershell 子系统。"""

    def test_ps_object_pipeline_fidelity(self):
        # R4：ssh 通道「字段全空」的同款命令在 PSRP 返回真实属性值（对象保真）
        rc, out, err = self.xexec_ps(
            "Get-Process | Sort-Object CPU -Descending | Select-Object -First 3 Name,CPU")
        self.assertEqual(rc, 0, err)
        self.assertRegex(out, r"CPU\s*:\s*\d")

    def test_ps_chinese_no_utf8_header(self):
        # R4：协议层序列化，中文免 UTF8 头、免 iconv
        rc, out, err = self.xexec_ps('"中文输出：协议层"')
        self.assertEqual(rc, 0, err)
        self.assertIn("中文输出：协议层", out)

    def test_ps_scriptblock_exit_not_passed(self):
        # R4 rc 语义锚：scriptblock exit N 不进进程 rc（实测 rc=0）。
        # 若某天透传 → 更新文档 ps 车道退出码语义
        rc, out, err = self.xexec_ps("exit 7")
        self.assertEqual(rc, 0)


class TestScheduledTask(LiveBase):
    def test_main_redirect_lifecycle(self):
        # 文档长驻法：main *> log 才合法（裸 *> 假成功：结果 0 但无日志）
        task = TAG
        job, log = f"{task}-job.ps1", f"{task}.log"
        reg, cln = f"{task}-reg.ps1", f"{task}-clean.ps1"
        self.push_script(job, (
            "function main {\n"
            "    \"ran-at $(Get-Date -Format s)\"\n"
            "    \"cwd= $(Get-Location).Path\"\n"
            "}\n"
            f"main *> {WIN_STAGING}\\{log}\n"))
        # clean 先推先挂：SilentlyContinue，任务/文件不存在也能安全跑
        self.push_script(cln, (
            f"Unregister-ScheduledTask {task} -Confirm:$false -ErrorAction SilentlyContinue\n"
            f"Remove-Item {WIN_STAGING}/{job},{WIN_STAGING}/{log},"
            f"{WIN_STAGING}/{reg},{WIN_STAGING}/{cln} -ErrorAction SilentlyContinue\n"
            f"if (Get-ScheduledTask {task} -ErrorAction SilentlyContinue) {{ 'TASK-STILL-THERE' }}\n"))
        self.addCleanup(self.run_remote_script, cln)  # 无论断言走到哪都注销+清场
        self.push_script(reg, (
            "$pwsh = (Get-Command pwsh).Source\n"
            f"Register-ScheduledTask {task} -Action "
            f"(New-ScheduledTaskAction $pwsh -Argument '-NoProfile -File {WIN_STAGING}\\{job}') "
            "-Force | Out-Null\n"
            f"Start-ScheduledTask {task}\n"))

        rc, out, err = self.xexec("pwsh", "-NoProfile", "-File",
                                  f"{WIN_STAGING}\\{reg}")
        self.assertEqual(rc, 0, err)
        time.sleep(10)
        rc, out, err = self.xexec("pwsh", "-NoProfile", "-Command",
                                  "Get-ScheduledTaskInfo", task)
        self.assertEqual(rc, 0, err)
        m = re.search(r"LastTaskResult[^0-9]*(\d+)", out)
        self.assertIsNotNone(m, f"状态输出异常: {out!r}")
        self.assertEqual(m.group(1), "0")     # 任务成功（非 267009 运行中/其他退出码）
        rc, out, err = self.xexec("Get-Content", f"{WIN_STAGING}\\{log}")
        self.assertEqual(rc, 0, err)
        self.assertIn("ran-at", out)          # 日志在（裸 *> 模式此处必空，回归点）
        self.assertIn("System32", out)        # R3：任务默认 cwd=C:\Windows\System32

    def run_remote_script(self, name):
        """跑已推到远端的清理脚本：注销任务 + 删文件（含自身），并验证真清干净。"""
        rc, out, err = self.xexec("pwsh", "-NoProfile", "-File",
                                  f"{WIN_STAGING}\\{name}")
        self.assertEqual(rc, 0, f"清理脚本失败: {err or out}")
        self.assertNotIn("TASK-STILL-THERE", out)


if __name__ == "__main__":
    unittest.main()
