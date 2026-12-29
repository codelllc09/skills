#!/usr/bin/env bash
# 按 skills.yaml 装齐 skill：清单在 yaml，注释掉或删掉条目即不装；重跑即更新。用法: bash install.sh
# 依赖：node/npm（npx skills CLI）、git、Python + PyYAML。安装时不运行 uv。
set -euo pipefail
case "${OSTYPE:-}" in msys*|cygwin*) export PYTHONUTF8="${PYTHONUTF8:-1}" ;; esac

HERE="$(cd "$(dirname "$0")" && pwd)"
CFG="$HERE/skills.yaml"
PY="${PI_SKILLS_PY:-}"
if [ -z "$PY" ]; then
  for cand in "$HOME/.virtualenvs/main/bin/python" "$HOME/.virtualenvs/main/Scripts/python.exe" python3 python py; do
    if { [ -x "$cand" ] || command -v "$cand" >/dev/null 2>&1; } && "$cand" -c 'import sys' >/dev/null 2>&1; then
      PY="$cand"; break
    fi
  done
fi
[ -n "$PY" ] || PY="python3"

# 只替换发布文件，保留目标目录中的环境、模型和缓存。
sync_uv_skill() {
    "$PY" - "$1" "$2" <<'PY'
import os, shutil, sys, tempfile
from pathlib import Path

source, dest = map(Path, sys.argv[1:])
try:
    source = source.resolve(strict=True)
    if dest.is_symlink() or dest.resolve() == source:
        sys.exit("destination must be an independent skill directory")
    dest = dest.resolve()
    for rel in ("pyproject.toml", "uv.lock", "scripts/run.py", "SKILL.md"):
        if not (source / rel).is_file():
            sys.exit(f"missing {rel}")
    patterns = ["pyproject.toml", "uv.lock", ".gitignore", "scripts/*.py",
                "references/*.md", "agents/*.yaml"]
    # Optional additions are relative file patterns, never recursive directory copies.
    manifest = source / "install-files.txt"
    if manifest.is_symlink():
        sys.exit(f"unexpected link: {manifest.name}")
    if manifest.is_file():
        patterns.append(manifest.name)
        for line in manifest.read_text(encoding="utf-8").splitlines():
            pattern = line.strip()
            if not pattern or pattern.startswith("#"):
                continue
            parts = pattern.split("/")
            if (any(not p or p.startswith(".") or p == "__pycache__" for p in parts)
                    or any(c in pattern for c in ("\\", ":", "**"))
                    or any(c in "/".join(parts[:-1]) for c in "*?[")):
                sys.exit(f"invalid install pattern: {pattern}")
            patterns.append(pattern)
    patterns.append("SKILL.md")
    files = {}
    for pattern in patterns:
        for src in source.glob(pattern):
            target = dest / src.relative_to(source)
            if src.resolve() != src or target.resolve() != target:
                sys.exit(f"unexpected link: {src.name}")
            if src.is_file() and (not src.name.startswith(".") or src.name == ".gitignore"):
                files[src] = target
    for src, target in files.items():
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as tmp:
            name = Path(tmp.name)
        try:
            shutil.copy2(src, name)
            os.replace(name, target)
        finally:
            name.unlink(missing_ok=True)
except (OSError, RuntimeError) as exc:
    sys.exit(f"sync: {exc}")
PY
}

if [ "$#" -gt 0 ]; then
    if [ "$1" != --sync-uv-skill ] || [ "$#" -ne 3 ]; then
        echo "用法: bash install.sh [--sync-uv-skill 源目录 目标目录]" >&2
        exit 2
    fi
    sync_uv_skill "$2" "$3"
    exit 0
fi

"$PY" -c 'import yaml' 2>/dev/null || { echo "请将 PI_SKILLS_PY 指向已安装 PyYAML 的 Python" >&2; exit 2; }
command -v npx >/dev/null || { echo "需要 node/npm（npx）" >&2; exit 2; }

# 清单 → 计划行（\x1f 分隔，保留空字段），bash 逐行执行
PLAN="$(mktemp)"; trap 'rm -f "$PLAN"' EXIT
"$PY" - "$CFG" "$HERE" <<'PY' > "$PLAN"
import os, sys, yaml
if sys.platform == "win32":
    sys.stdout.reconfigure(newline="\n")
cfg = yaml.safe_load(open(sys.argv[1], encoding="utf-8")) or {}
here = sys.argv[2]
US = "\x1f"
print(US.join(["meta", cfg.get("agent", "pi"), os.path.expanduser(cfg.get("target", "~/.agents/skills"))]))
for e in cfg.get("npx") or []:
    src = e["source"]; src = os.path.join(here, src) if src.startswith(".") else src
    names = e.get("skills") or []
    private = e.get("uv_skills") or []
    if private:
        if e["source"] != ".":
            sys.exit("uv_skills 只支持本仓库")
        base = os.path.join(here, "skills")
        local = sorted(n for n in os.listdir(base) if os.path.isfile(os.path.join(base, n, "SKILL.md")))
        for name in private:
            if name not in local:
                sys.exit(f"找不到本地 skill {name}")
            if not names or name in names:
                print(US.join(["uv-skill", name]))
        names = [n for n in (names or local) if n not in private]
        if not names:
            continue
    guard = e["source"] == "." and (not names or "git-guard" in names)
    print(US.join(["npx", src, " ".join(names), e.get("expect_license") or "", "guard" if guard else ""]))
for e in cfg.get("sparse") or []:
    print(US.join(["sparse", e["source"], e["path"], e["name"]]))
    for p in e.get("patches") or []:
        print(US.join(["patch", e["name"], p["file"], p["sed"]]))
for e in cfg.get("clone") or []:
    print(US.join(["clone", e["source"], e["name"], " ".join(e["tag_command"]), e.get("tag_regex") or ""]))
PY

# fetch_dir <git-url> <repo-内子目录> <目标目录> —— 稀疏拉取：只拉提交/树对象与该目录的 blob（整仓浅克隆 ~100 MB 时此处 ~2 MB）
#   来源 sha 写入 <目标>/.upstream 作锚点；上游已删的文件按清单求差后逐个删（显式路径）
fetch_dir() {
    local url=$1 path=$2 dest=$3 tmp sha
    tmp="$(mktemp -d)"
    git clone -q --depth 1 --filter=blob:none --sparse "$url" "$tmp"
    git -C "$tmp" sparse-checkout set "$path"
    mkdir -p "$dest"; cp -a "$tmp/$path/." "$dest/"
    (cd "$tmp/$path" && find . -type f ! -path '*/__pycache__/*' | sort) > "$tmp/.src"
    (cd "$dest" && find . -type f ! -path '*/__pycache__/*' ! -name .upstream | sort) > "$tmp/.dst"
    comm -13 "$tmp/.src" "$tmp/.dst" | while IFS= read -r f; do rm "$dest/$f"; done
    sha="$(git -C "$tmp" rev-parse HEAD)"
    [ "$(cat "$dest/.upstream" 2>/dev/null)" = "$url $sha" ] || printf '%s %s\n' "$url" "$sha" > "$dest/.upstream"
    rm -r "$tmp"
}

AGENT=pi TARGET="$HOME/.agents/skills" ANCHORS=()
while IFS=$'\x1f' read -r -a f <&3; do   # 计划走 FD 3：子进程（npx/git）吃不到循环的 stdin
    [ "${#f[@]}" -gt 0 ] && f[$(( ${#f[@]} - 1 ))]="${f[$(( ${#f[@]} - 1 ))]%$'\r'}"
    case "${f[0]}" in
    meta)   AGENT="${f[1]}"; TARGET="${f[2]}" ;;
    uv-skill) sync_uv_skill "$HERE/skills/${f[1]}" "$TARGET/${f[1]}" ;;
    npx)    src="${f[1]}"; skills="${f[2]:-}"; lic="${f[3]:-}"
            args=(); for s in $skills; do args+=(-s "$s"); done
            before=""
            if [ "${f[4]:-}" = guard ]; then
                upgrade="$HERE/skills/git-guard/scripts/upgrade.py"
                before="$("$PY" -I "$upgrade" --fingerprint "$TARGET/git-guard")"
            fi
            npx -y skills add "$src" -g -y -a "$AGENT" "${args[@]}" </dev/null
            if [ -n "$before" ]; then
                after="$("$PY" -I "$upgrade" --fingerprint "$TARGET/git-guard")"
                if [ -n "$after" ] && [ "$before" != "$after" ]; then
                    "$PY" -I "$upgrade" --registered --bash "$BASH" ||
                        echo "警告: git-guard 升级巡检有未解决项，见上方结果" >&2
                fi
            fi
            [ -z "$lic" ] || for s in $skills; do
                grep -q "$lic" "$TARGET/$s/LICENSE.txt" 2>/dev/null || echo "警告: $s 的 LICENSE.txt 不含「$lic」，请人工核对" >&2
            done ;;
    sparse) fetch_dir "${f[1]}" "${f[2]}" "$TARGET/${f[3]}"; ANCHORS+=("${f[3]}=$(cut -d' ' -f2 "$TARGET/${f[3]}/.upstream" | cut -c1-12)") ;;
    patch)  sed -i "${f[3]}" "$TARGET/${f[1]}/${f[2]}" ;;
    clone)  url="${f[1]}"; name="${f[2]}"; read -r -a cmd <<< "${f[3]}"; regex="${f[4]:-}"
            dest="$TARGET/$name"; ref=main
            ver="$("${cmd[@]}" 2>/dev/null | grep -oE "$regex" | head -1 || true)"
            [ -n "$ver" ] && git ls-remote --exit-code -q "$url" "refs/tags/$ver" >/dev/null 2>&1 && ref="$ver"
            if [ -d "$dest/.git" ]; then git -C "$dest" fetch -q --depth 1 origin "$ref" && git -C "$dest" checkout -q --detach FETCH_HEAD
            else git clone -q --depth 1 --branch "$ref" "$url" "$dest"; fi
            ANCHORS+=("$name=$ref") ;;
    esac
done 3< "$PLAN"

echo "自有 $(git -C "$HERE" rev-parse --short=12 HEAD)  第三方 $(grep -oE '"commit": "[0-9a-f]{12}' "$(dirname "$TARGET")/.skill-lock.json" 2>/dev/null | cut -d'"' -f4 | sort -u | tr '\n' ' ') ${ANCHORS[*]}"
