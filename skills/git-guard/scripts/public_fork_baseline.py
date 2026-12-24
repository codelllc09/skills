#!/usr/bin/env python3
"""Public upstream baseline for forks of someone else's public GitHub repository.

Only exact values already present in the public upstream parent's history or
tree are allowed for the current scan. The decision is made per run and never
written to the global allow list. Detection fails closed when GitHub metadata
is unavailable or the upstream parent is private or maintained by us.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from urllib.parse import urlparse

GITHUB_HOST = "github.com"
EMAIL_IN_IDENTITY = re.compile(r"<([^<>]+)>\s*$")


def _git(repo, *args, timeout=60):
    try:
        return subprocess.run(
            ["git", "-C", repo, *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None


def _remotes(repo):
    result = _git(repo, "remote", "-v")
    if result is None or result.returncode != 0:
        return {}
    remotes = {}
    for line in result.stdout.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0] not in remotes:
            remotes[parts[0]] = parts[1]
    return remotes


def _github_slug(url):
    url = url.strip()
    if url.startswith("git@"):
        host, _, path = url[4:].partition(":")
    elif "://" in url:
        parsed = urlparse(url)
        host = parsed.hostname or ""
        path = parsed.path.lstrip("/")
    else:
        return None
    if host.lower() != GITHUB_HOST:
        return None
    if path.endswith(".git"):
        path = path[:-4]
    parts = [part for part in path.split("/") if part]
    if len(parts) != 2:
        return None
    return f"{parts[0]}/{parts[1]}"


def _gh_api(endpoint):
    if not shutil.which("gh"):
        return None
    try:
        result = subprocess.run(
            ["gh", "api", "--cache", "1h", endpoint],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0:
        return None
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError:
        return None


def _find_parent_remote(remotes, parent_full_name):
    wanted = parent_full_name.lower()
    for name, url in remotes.items():
        slug = _github_slug(url)
        if slug and slug.lower() == wanted:
            return name
    return None


def _parent_ref(repo, remote):
    result = _git(repo, "symbolic-ref", "-q", f"refs/remotes/{remote}/HEAD")
    if result is not None and result.returncode == 0 and result.stdout.strip():
        return result.stdout.strip()
    for branch in ("main", "master"):
        ref = f"refs/remotes/{remote}/{branch}"
        check = _git(repo, "rev-parse", "--verify", "-q", ref)
        if check is not None and check.returncode == 0:
            return ref
    result = _git(repo, "for-each-ref", "--format=%(refname)", f"refs/remotes/{remote}/")
    if result is not None and result.returncode == 0:
        refs = [
            ref
            for ref in result.stdout.splitlines()
            if ref.strip() and not ref.strip().endswith("/HEAD")
        ]
        if refs:
            return refs[0]
    return None


def _git_common_dir(repo):
    result = _git(repo, "rev-parse", "--git-common-dir")
    if result is None or result.returncode != 0 or not result.stdout.strip():
        return None
    path = result.stdout.strip()
    if not os.path.isabs(path):
        path = os.path.join(repo, path)
    return os.path.normcase(os.path.realpath(path))


def _repo_common_dir(path):
    """只对仓库/worktree 根路径返回 common gitdir；子目录登记不算已登记。"""
    top = _git(path, "rev-parse", "--show-toplevel")
    if top is None or top.returncode != 0 or not top.stdout.strip():
        return None
    if os.path.normcase(os.path.realpath(top.stdout.strip())) != os.path.normcase(os.path.realpath(path)):
        return None
    return _git_common_dir(path)


def _configured_remotes(cfg, repo):
    repo_real = os.path.normcase(os.path.realpath(repo))
    repo_common = _git_common_dir(repo)
    for value in (cfg.get("repos") or {}).values():
        path = os.path.expanduser(str(value.get("path", "")))
        if not path:
            continue
        if path == repo or os.path.normcase(os.path.realpath(path)) == repo_real:
            return list(value.get("remotes") or [])
        if os.path.isdir(path) and repo_common and _repo_common_dir(path) == repo_common:
            return list(value.get("remotes") or [])
    return []


def finding_value(finding):
    if finding.get("dim") in ("author", "committer"):
        match = EMAIL_IN_IDENTITY.search(finding.get("match", ""))
        if match:
            return match.group(1)
        return None
    if finding.get("dim") == "content":
        return finding.get("match")
    return None


class PublicForkBaseline:
    def __init__(self, repo, remote, parent_full_name, parent_remote, parent_ref):
        self.repo = repo
        self.remote = remote
        self.parent_full_name = parent_full_name
        self.parent_remote = parent_remote
        self.parent_ref = parent_ref
        self._cache = {}
        self._commit_emails = None

    def _load_commit_emails(self):
        if self._commit_emails is not None:
            return self._commit_emails
        result = _git(self.repo, "log", self.parent_ref, "--format=%ae%n%ce")
        emails = set()
        if result is not None and result.returncode == 0:
            emails = {line.strip().lower() for line in result.stdout.splitlines() if line.strip()}
        self._commit_emails = emails
        return emails

    def _grep_tree(self, value):
        result = _git(
            self.repo,
            "grep",
            "-F",
            "-q",
            "-I",
            "-e",
            value,
            self.parent_ref,
            "--",
        )
        return result is not None and result.returncode == 0

    def _history_has(self, value):
        result = _git(
            self.repo,
            "log",
            "-n",
            "1",
            "--format=%H",
            "-S",
            value,
            self.parent_ref,
            "--",
            timeout=30,
        )
        return result is not None and result.returncode == 0 and bool(result.stdout.strip())

    def _message_has(self, value):
        result = _git(
            self.repo,
            "log",
            "-n",
            "1",
            "--format=%H",
            "--fixed-strings",
            f"--grep={value}",
            self.parent_ref,
            timeout=30,
        )
        return result is not None and result.returncode == 0 and bool(result.stdout.strip())

    def contains(self, value):
        if not value:
            return False
        if value in self._cache:
            return self._cache[value]
        allowed = value.lower() in self._load_commit_emails()
        if not allowed:
            allowed = self._grep_tree(value)
        if not allowed:
            allowed = self._history_has(value)
        if not allowed:
            allowed = self._message_has(value)
        self._cache[value] = allowed
        return allowed


def detect_public_fork_baseline(repo, remote=None, cfg=None):
    """Return a lazy upstream baseline, or None when public-fork status is unproven."""
    remotes = _remotes(repo)
    if not remotes:
        return None
    if remote:
        candidates = [remote] if remote in remotes else []
    else:
        candidates = [name for name in _configured_remotes(cfg or {}, repo) if name in remotes]
        if not candidates:
            candidates = list(remotes)
    for name in candidates:
        slug = _github_slug(remotes[name])
        if not slug:
            continue
        fork = _gh_api(f"repos/{slug}")
        if not isinstance(fork, dict) or fork.get("fork") is not True:
            continue
        parent = fork.get("parent") or fork.get("source")
        if not isinstance(parent, dict):
            continue
        parent_full = parent.get("full_name")
        if not parent_full:
            continue
        parent_meta = _gh_api(f"repos/{parent_full}")
        if not isinstance(parent_meta, dict):
            continue
        if parent_meta.get("private") is not False:
            continue
        if parent_meta.get("visibility") not in (None, "public"):
            continue
        permissions = parent_meta.get("permissions")
        if not isinstance(permissions, dict):
            continue
        if any(permissions.get(key) for key in ("push", "admin", "maintain")):
            continue
        parent_remote = _find_parent_remote(remotes, parent_full)
        if not parent_remote:
            continue
        ref = _parent_ref(repo, parent_remote)
        if not ref:
            continue
        return PublicForkBaseline(repo, name, parent_full, parent_remote, ref)
    return None


def filter_public_fork_findings(findings, repo, remote, cfg):
    """Drop findings whose exact value already exists in confirmed public upstream."""
    if not findings:
        return findings, None
    baseline = detect_public_fork_baseline(repo, remote, cfg)
    if baseline is None:
        return findings, None
    kept = []
    allowed = 0
    for finding in findings:
        value = finding_value(finding)
        if value is not None and baseline.contains(value):
            allowed += 1
            continue
        kept.append(finding)
    return kept, (baseline, allowed) if allowed else None
