#!/usr/bin/env bash
# 新机复现入口：装齐本仓库 skill 与推荐的第三方 skill 到用户级 ~/.agents/skills/（pi、Codex 共读）
# 用法: bash install.sh [agents]    agents 默认 pi；"*" 给所有检测到的 agent 建链
# 更新 = 重跑本脚本。唯一例外：visualize（OpenAI 专有，仅本地）随 home repo 恢复，不在此仓。
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
AGENTS="${1:-pi}"
LOCK="$HOME/.agents/.skill-lock.json"

npx_install() {  # npx_install <source> [<skill>...]   不列 skill 则装该源全部；已装会重拷，故总是最新
    local src=$1; shift
    local args=(); for s in "$@"; do args+=(-s "$s"); done
    npx -y skills add "$src" -g -y -a "$AGENTS" "${args[@]}"
}

# fetch_dir <git-url> <repo-内子目录> <目标目录> —— 稀疏拉取仓库子目录：只拉提交/树对象与该目录的 blob（整仓浅克隆 ~100 MB 时此处 ~2 MB）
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

# 1 自有 skill：本检出即源（本地路径；他人克隆同理）
npx_install "$HERE"

# 2 第三方 npx：pr（mattpocock/skills，MIT，上游无目录级 LICENSE）；Office 四件套（anthropics/skills，Apache-2.0）
npx_install mattpocock/skills pr
npx_install anthropics/skills docx xlsx pptx pdf
for s in docx xlsx pptx pdf; do   # 许可守卫：上游改过一次许可，非 Apache 即告警
    grep -q 'Apache License' "$HOME/.agents/skills/$s/LICENSE.txt" || echo "警告: $s 许可非 Apache-2.0，请人工核对 LICENSE.txt" >&2
done

# 3 skill-creator（openai/codex，Apache-2.0）：稀疏拉取 + 4 处本地适配（3 处 CODEX_HOME 路径 → ~/.pi/agent/skills；
#   quick_validate 放行 pi 的 disable-model-invocation 与 spec 的 compatibility，上游只认 5 键）
SC="$HOME/.agents/skills/skill-creator"
fetch_dir https://github.com/openai/codex.git codex-rs/skills/src/assets/samples/skill-creator "$SC"
sed -i -e 's#in `\$CODEX_HOME/skills`, or `~/\.codex/skills` when `CODEX_HOME` is unset\.#in `~/.pi/agent/skills`.#' \
       -e 's#"\${CODEX_HOME:-\$HOME/\.codex}/skills"#`~/.pi/agent/skills`#g' "$SC/SKILL.md"
sed -i 's#allowed_properties = {"name", "description", "license", "allowed-tools", "metadata"}#allowed_properties = {"name", "description", "license", "allowed-tools", "metadata", "disable-model-invocation", "compatibility"}#' "$SC/scripts/quick_validate.py"

# 4 tui-test（microsoft/tui-test，MIT）：按本机 CLI 版本钉 tag 浅克隆；CLI 升级后重跑
TT="$HOME/.agents/skills/tui-test"; TT_URL=https://github.com/microsoft/tui-test.git
TT_V="$(tui-test --version 2>/dev/null | grep -oE '[0-9]+\.[0-9]+\.[0-9]+' | head -1 || true)"
if [ -n "$TT_V" ] && git ls-remote --exit-code -q "$TT_URL" "refs/tags/$TT_V" >/dev/null 2>&1; then TT_REF="$TT_V"; else TT_REF=main; fi
if [ -d "$TT/.git" ]; then
    git -C "$TT" fetch -q --depth 1 origin "$TT_REF" && git -C "$TT" checkout -q --detach FETCH_HEAD && echo "tui-test: 已更新到 $TT_REF"
else
    git clone -q --depth 1 --branch "$TT_REF" "$TT_URL" "$TT" && echo "tui-test: 已克隆 $TT_REF"
fi

echo "锚点: 自有 $(git -C "$HERE" rev-parse --short=12 HEAD)  第三方 $(grep -oE '"commit": "[0-9a-f]{12}' "$LOCK" | cut -d'"' -f4 | sort -u | tr '\n' ' ') skill-creator $(cut -d' ' -f2 "$SC/.upstream" | cut -c1-12) tui-test $TT_REF"
