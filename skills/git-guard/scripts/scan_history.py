#!/usr/bin/env python3
"""git-guard scanner — 全维扫描 git 历史中的敏感信息。

六维：历史 blob / 提交信息 / 作者与提交者身份 / 悬空对象 / ignored-in-history / 工作树。
pattern = 内置 baseline + 配置(~/.pi/agent/privacy-scan.json) 的 identityRegex。
退出码：0 = 零发现（可 push）；1 = 有发现；2 = 用法/环境错误。
用法：scan_history.py <repo> [--config PATH] [--since SHA] [--json]
"""
import argparse, json, os, re, subprocess, sys

sys.dont_write_bytecode = True
if sys.platform == "win32":
    for _stream in (sys.stdout, sys.stderr):
        if hasattr(_stream, "reconfigure"):
            try:
                _stream.reconfigure(encoding="utf-8")
            except Exception:
                pass

try:
    from public_fork_baseline import filter_public_fork_findings
except Exception:
    filter_public_fork_findings = None

BINARY_EXTS = {".wav", ".mp3", ".m4a", ".flac", ".ogg", ".aac", ".png", ".jpg", ".jpeg",
               ".gif", ".webp", ".bmp", ".ico", ".pdf", ".zip", ".gz", ".tgz", ".bz2",
               ".ttf", ".otf", ".woff", ".woff2", ".pyc", ".so", ".bin", ".wav"}

# (维度, 严重度, 正则) — identityRegex 从配置追加为 high
BASELINE = [
    ("home_path", "high",   r"/home/[A-Za-z0-9_.-]+"),
    ("mac_home_path", "high", r"/Users/[A-Za-z0-9_.-]+"),
    ("win_home_path", "high", r"(?i:\b[A-Za-z]:[\\/]+Users[\\/]+[A-Za-z0-9_.-]+)"),
    ("token",     "high",   r"\b(?:ghp|gho|ghu|ghs)_[A-Za-z0-9]{20,}\b|\bnpm_[A-Za-z0-9]{20,}\b|\bsk-[A-Za-z0-9]{20,}\b|\bxox[baprs]-[A-Za-z0-9-]+\b"),
    ("cookie",    "high",   r"\bSESSDATA\b|\bbili_jct\b|\bDedeUserID\b"),
    ("cookie_file", "low",  r"\bcookies[A-Za-z0-9_.-]*\.txt\b"),
    ("ssh",       "high",   r"\bssh://\S+"),
    ("priv_ip",   "low",    r"(?<![\w.])(?:10\.\d+\.\d+\.\d+|192\.168\.\d+\.\d+|172\.(?:1[6-9]|2\d|3[01])\.\d+\.\d+)(?![\w.])"),
    ("email",     "low",    r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
    ("mac",       "low",    r"\b(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}\b"),
    ("ip_port",   "low",    r"\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}:\d{2,5}\b"),
]

def git(repo, *args, binary=False):
    r = subprocess.run(["git", "-C", repo, *args], capture_output=True)
    if r.returncode != 0:
        err = r.stderr.decode("utf-8", "replace").strip()
        raise RuntimeError(f"git {' '.join(args)} failed (rc={r.returncode}): {err}")
    return r.stdout if binary else r.stdout.decode("utf-8", "replace")

def is_binary(data):
    return b"\x00" in data[:8192]

def load_config(path):
    try:
        return json.load(open(path, encoding="utf-8"))
    except FileNotFoundError:
        return {}

def compile_patterns(cfg):
    pats = list(BASELINE)
    for s in cfg.get("identityRegex", []):
        pats.append(("identity", "high", s))
    allow = [re.compile(x) for x in cfg.get("allowRegex", [])]
    allowed_emails = set(cfg.get("allowedEmails", []))
    return [(n, sev, re.compile(p)) for n, sev, p in pats], allow, allowed_emails

def allowed(m, allow_re, allowed_emails):
    if m in allowed_emails:
        return True
    return any(a.fullmatch(m) or a.search(m) for a in allow_re)

# RFC 2606 / RFC 6761 保留占位域名：不会是真实个人邮箱，默认不计发现
def is_reserved_email(value):
    if not isinstance(value, str) or "@" not in value:
        return False
    domain = value.rsplit("@", 1)[1].strip().lower().rstrip(".")
    if not domain or "." not in domain:
        return False
    for base in ("example.com", "example.net", "example.org"):
        if domain == base or domain.endswith("." + base):
            return True
    return any(domain.endswith(s) for s in (".example", ".invalid", ".test", ".localhost"))

def apply_public_baseline(findings, repo, remote, cfg, notes):
    if not findings or filter_public_fork_findings is None:
        return findings
    kept, used = filter_public_fork_findings(findings, repo, remote, cfg)
    if used:
        baseline, allowed = used
        note = (f"public upstream baseline: {baseline.parent_full_name} "
                f"({baseline.parent_ref}) allowed {allowed} finding(s)")
        notes.append(note)
        print(f"# {note}", file=sys.stderr)
    return kept

def unquote_path(p):
    """还原 git diff 对非 ASCII/含空格路径的 C 风格引号转义（\303\251 → é）。"""
    if len(p) >= 2 and p[0] == p[-1] == '"':
        p = p[1:-1]
        try:
            p = p.encode("latin-1").decode("unicode_escape").encode("latin-1").decode("utf-8")
        except (UnicodeDecodeError, UnicodeEncodeError):
            pass
    return p

def scan_text(text, where, pats, allow, allowed_emails, findings):
    for name, sev, rx in pats:
        for m in set(rx.findall(text)):
            if isinstance(m, tuple):
                m = m[0]
            if name == "email" and is_reserved_email(m):
                continue
            if allowed(m, allow, allowed_emails):
                continue
            findings.append({"dim": "content", "kind": name, "sev": sev,
                             "match": m, "where": where})

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("repo")
    ap.add_argument("--config", default=os.path.expanduser("~/.pi/agent/privacy-scan.json"))
    ap.add_argument("--since", default=None, help="只扫该 sha 之后的新提交（增量模式，blob/信息/作者维受限）")
    ap.add_argument("--to", default="HEAD", help="增量扫描的上界（默认 HEAD；pre-push 传 local_sha）")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--staged", action="store_true", help="回归检查：只扫暂存区(git diff --cached)，commit 前用")
    ap.add_argument("--push", action="store_true", help="push 门禁：自动解析 @{upstream}..HEAD 增量扫描待推送提交")
    ap.add_argument("--msg-file", default=None, help="commit-msg 门禁：只扫该文本文件（提交信息落库前审查）")
    ap.add_argument("--remote", default=None, help="push 远端名（仅对该远端启用已确认公开 fork 的上游基线）")
    a = ap.parse_args()
    repo = os.path.expanduser(a.repo)
    probe = subprocess.run(["git", "-C", repo, "rev-parse", "--git-dir"], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if probe.returncode != 0:
        print(f"not a git repo: {repo}", file=sys.stderr); return 2

    cfg = load_config(a.config)
    pats, allow, allowed_emails = compile_patterns(cfg)
    findings, notes = [], []
    baseline_remote = a.remote
    if baseline_remote is None and a.push:
        br = git(repo, "branch", "--show-current").strip()
        if br:
            r = subprocess.run(["git", "-C", repo, "config", "--get", f"branch.{br}.remote"],
                               capture_output=True, text=True, encoding="utf-8", errors="replace")
            if r.returncode == 0 and r.stdout.strip() and r.stdout.strip() != ".":
                baseline_remote = r.stdout.strip()

    if a.msg_file:  # commit-msg 门禁：提交信息落库前审查（绝对路径/敏感串/身份串）
        try:
            text = open(a.msg_file, encoding="utf-8", errors="replace").read()
        except OSError as e:
            print(f"cannot read msg file: {e}", file=sys.stderr); return 2
        scan_text(text, "commit-msg", pats, allow, allowed_emails, findings)
        findings = apply_public_baseline(findings, repo, baseline_remote, cfg, notes)
        high = sum(1 for f in findings if f["sev"] == "high")
        for f in findings:
            print(f"[{f['sev'].upper():4}] {f['kind']:20} {f['match'][:60]!r} @ commit-msg")
        print(f"--- commit-msg check: {len(findings)} finding(s) (high {high})")
        return 1 if findings else 0

    if a.staged:  # 回归检查：提交前扫暂存区，防止清洗动作把敏感串写回历史
        staged = git(repo, "diff", "--cached", "-U0")
        cur = "staged"
        for hunk in staged.splitlines():
            if hunk.startswith("+++ "):
                # +++ b/path → 记录当前文件，finding 落到具体文件（git 对非 ASCII 路径会加引号转义，需还原）
                p = hunk[4:].strip()
                if p.startswith('"'):
                    p = unquote_path(p)
                cur = p[2:] if p.startswith("b/") else p
            elif hunk.startswith("+"):
                scan_text(hunk[1:], cur, pats, allow, allowed_emails, findings)
        findings = apply_public_baseline(findings, repo, baseline_remote, cfg, notes)
        high = sum(1 for f in findings if f["sev"] == "high")
        for f in findings:
            print(f"[{f['sev'].upper():4}] {f['kind']:20} {f['match'][:60]!r} @ {f['where']}")
        if findings:
            files = sorted({f["where"] for f in findings if f["where"] != "staged"})
            print(f"--- 涉及文件 {len(files)} 个：")
            for p in files:
                print(f"    {p}")
        print(f"--- staged regression: {len(findings)} finding(s) (high {high})")
        return 1 if findings else 0

    revrange = ["--all"]
    if a.push:
        up = subprocess.run(["git", "-C", repo, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}"],
                            capture_output=True, text=True, encoding="utf-8", errors="replace")
        ref = up.stdout.strip() if up.returncode == 0 else None
        if not ref:  # 无 upstream → 回退 origin/<当前分支>
            br = git(repo, "branch", "--show-current").strip()
            if br:
                r2 = subprocess.run(["git", "-C", repo, "rev-parse", "--verify", "-q",
                                     f"origin/{br}"], capture_output=True, text=True, encoding="utf-8", errors="replace")
                if r2.returncode == 0:
                    ref = f"origin/{br}"
        if not ref:
            print("no upstream / origin/<branch> — use --since <sha> or run a full scan", file=sys.stderr)
            return 2
        sha = git(repo, "rev-parse", f"{ref}^{{commit}}").strip()
        print(f"# push gate: {ref}..HEAD ({sha[:8]})", file=sys.stderr)
        revrange = [f"{sha}..HEAD"]
    elif a.since:
        resolved = {}
        for label, rev in (("--since", a.since), ("--to", a.to)):
            verify = subprocess.run(["git", "-C", repo, "rev-parse", "--verify", "-q", f"{rev}^{{commit}}"],
                                    capture_output=True, text=True, encoding="utf-8", errors="replace")
            if verify.returncode != 0:
                print(f"invalid {label} revision: {rev} (not found in local object store) — refusing incremental scan",
                      file=sys.stderr)
                return 2
            resolved[label] = verify.stdout.strip()
        revrange = [f"{resolved['--since']}..{resolved['--to']}"]

    # --- 1. 历史 blob（+ 增量模式下限制到新提交的对象） ---
    objs = git(repo, "rev-list", "--objects", *revrange)
    paths, seen = {}, set()
    for line in objs.splitlines():
        if not line.strip():
            continue
        sha, _, p = line.partition(" ")
        if p:
            paths.setdefault(sha, p)
    for sha, p in paths.items():
        if git(repo, "cat-file", "-t", sha).strip() != "blob":
            continue
        ext = os.path.splitext(p)[1].lower()
        data = git(repo, "cat-file", "blob", sha, binary=True)
        if ext in BINARY_EXTS or is_binary(data):
            notes.append(f"binary skipped: {p}")
            continue
        scan_text(data.decode("utf-8", "replace"), f"blob:{p}", pats, allow, allowed_emails, findings)

    # --- 2. 提交信息 + 3. 作者/提交者身份 ---
    log = git(repo, "log", *revrange, "--format=%H%x00%an%x00%ae%x00%cn%x00%ce%x00%s%x00%b%x01")
    for rec in log.split("\x01"):
        if not rec.strip():
            continue
        sha, an, ae, cn, ce, subj, body = (rec.strip("\n\x00").split("\x00") + [""] * 7)[:7]
        scan_text(f"{subj}\n{body}", f"msg:{sha[:8]}", pats, allow, allowed_emails, findings)
        for who, mail in (("author", ae), ("committer", ce)):
            if mail and not is_reserved_email(mail) and mail not in allowed_emails and not allowed(mail, allow, allowed_emails):
                findings.append({"dim": who, "kind": "identity_email", "sev": "high",
                                 "match": f"{an if who=='author' else cn} <{mail}>", "where": f"{sha[:8]}"})

    # --- 4. 悬空对象（重写前的残留） ---
    fsck = git(repo, "fsck", "--unreachable", "--no-reflogs")
    for line in fsck.splitlines():
        m = re.match(r"unreachable blob ([0-9a-f]{40})", line)
        if not m:
            continue
        data = git(repo, "cat-file", "blob", m.group(1), binary=True)
        if not is_binary(data):
            scan_text(data.decode("utf-8", "replace"), f"dangling:{m.group(1)[:8]}",
                      pats, allow, allowed_emails, findings)

    # --- 5. ignored-in-history：历史上出现过的路径 × 当前 .gitignore 规则 ---
    if not a.since:  # 全量专属维度
        hist_paths = sorted({p for p in paths.values() if p})
        for p in hist_paths:
            r = subprocess.run(["git", "-C", repo, "check-ignore", "--quiet", "--", p],
                               capture_output=True)
            if r.returncode == 0:  # 会被今天的规则忽略 = 曾出现在历史 = 违规
                commits = git(repo, "log", "--all", "--oneline", "--", p).strip().splitlines()
                findings.append({"dim": "ignored_in_history", "kind": "tracked_then_ignored",
                                 "sev": "high", "match": p,
                                 "where": f"{len(commits)} commits, e.g. {commits[0][:8] if commits else '?'}"})

    # --- 6. 工作树（未提交内容也过一遍 pattern；gitignore 管不到这里） ---
    if not a.since:
        wt = subprocess.run(["git", "-C", repo, "status", "--porcelain", "-uall"],
                            capture_output=True, text=True, encoding="utf-8", errors="replace").stdout
        for line in wt.splitlines():
            p = line[3:].strip().strip('"')
            if p and ".." not in p and os.path.isfile(os.path.join(repo, p)):
                ext = os.path.splitext(p)[1].lower()
                if ext in BINARY_EXTS:
                    continue
                try:
                    scan_text(open(os.path.join(repo, p), "rb").read().decode("utf-8", "replace"),
                              f"worktree:{p}", pats, allow, allowed_emails, findings)
                except OSError:
                    pass

    findings = apply_public_baseline(findings, repo, baseline_remote, cfg, notes)
    high = sum(1 for f in findings if f["sev"] == "high")
    low = len(findings) - high
    if a.json:
        print(json.dumps({"findings": findings, "notes": notes, "high": high, "low": low},
                         ensure_ascii=False, indent=1))
    else:
        for f in findings:
            print(f"[{f['sev'].upper():4}] {f['dim']:18} {f['kind']:20} {f['match'][:60]!r:62} @ {f['where']}")
        print(f"---\nfindings: {len(findings)} (high {high} / low {low}); binary skipped: {len(notes)}")
    return 1 if findings else 0

if __name__ == "__main__":
    try:
        sys.exit(main())
    except RuntimeError as e:
        print(f"git-guard scan error: {e}", file=sys.stderr)
        sys.exit(2)
