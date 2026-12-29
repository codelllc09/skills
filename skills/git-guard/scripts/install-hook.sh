#!/usr/bin/env bash
# install-hook.sh — 把 privacy-gate 注入仓库的 pre-push（幂等；--remove 干净移除）
#
# 用法：install-hook.sh <repo-path>... [--staged] [--remove] [--refresh]
#   --verify 只读核验各仓实际使用的 hook，逐仓输出 JSON
#   --ensure 接手检查，限默认私有目录内的独立门禁，可补装或更新
#   --staged  额外装 pre-commit 暂存区层（commit 前扫暂存区，更早拦截）
#   --refresh 已存在的块原位替换为当前定义（其余行不动，仓级 PRIVACY_CFG 行位置不变）
# 块内不写死 git-guard 位置：$GIT_GUARD_HOME → ~/.agents/skills/git-guard → ~/.pi/agent/skills/git-guard，
#   都找不到即拦（fail-closed，与扫描器同纪律）
# 兼容两种布局：
#   无 core.hooksPath      → .git/hooks/pre-push（本机私有策略，不入版本库）
#   有 core.hooksPath      → 该路径下的 pre-push（相对路径按仓库根解析）
# 注入位置：shebang 之后、原有内容之前——原有脚本中段的 exit 0 不会短路门禁。
set -euo pipefail
unset CDPATH
# 从 Git 子进程调用时，仍以参数指定的仓库为准。
unset GIT_DIR GIT_COMMON_DIR GIT_WORK_TREE GIT_IMPLICIT_WORK_TREE GIT_INDEX_FILE GIT_OBJECT_DIRECTORY GIT_PREFIX

GATE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/pre-push-privacy"

# Canonicalize paths for comparison with git output (git uses C:/... on Windows).
canon_path() {
  local p
  p="$(realpath "$1" 2>/dev/null)" || return 1
  case "${OSTYPE:-}" in
    msys*|cygwin*)
      command -v cygpath >/dev/null 2>&1 || { echo "✗ 缺少 cygpath（需 Git Bash 的 usr/bin 在 PATH）" >&2; return 1; }
      cygpath -m -- "$p" 2>/dev/null || return 1 ;;
    *) printf '%s' "$p" ;;
  esac
}
MARK_BEGIN='# >>> privacy-gate (privacy-scrub) >>>'
MARK_END='# <<< privacy-gate (privacy-scrub) <<<'
SMARK_BEGIN='# >>> privacy-staged (git-guard) >>>'
SMARK_END='# <<< privacy-staged (git-guard) <<<'
MMARK_BEGIN='# >>> privacy-msg (git-guard) >>>'
MMARK_END='# <<< privacy-msg (git-guard) <<<'

# gg_block <script> <call-args> <mark-begin> <mark-end> —— 运行时定位 git-guard，缺失即拦
gg_block() {
  local s="$1" call="${2:-}"
  printf '%s\n' "$3"
  cat <<EOF
_GG="\${GIT_GUARD_HOME:-}"; [ -n "\$_GG" ] || for _d in "\$HOME/.agents/skills/git-guard" "\$HOME/.pi/agent/skills/git-guard"; do [ -x "\$_d/scripts/$s" ] && { _GG="\$_d"; break; }; done
[ -n "\$_GG" ] || { echo "✗ privacy: 找不到 git-guard（$s），设 GIT_GUARD_HOME 指向其目录" >&2; exit 1; }
"\$_GG/scripts/$s" $call || exit 1
EOF
  printf '%s\n' "$4"
}
SBLOCK="$(gg_block pre-commit-staged '' "$SMARK_BEGIN" "$SMARK_END")"
BLOCK="$(gg_block pre-push-privacy '"$@"' "$MARK_BEGIN" "$MARK_END")"
MBLOCK="$(gg_block pre-commit-msg '"$1"' "$MMARK_BEGIN" "$MMARK_END")"

stage_block() {
  case "$1" in
    pre-push)   blk="$BLOCK";  component=pre-push-privacy ;;
    pre-commit) blk="$SBLOCK"; component=pre-commit-staged ;;
    commit-msg) blk="$MBLOCK"; component=pre-commit-msg ;;
  esac
  mb="${blk%%$'\n'*}"
  me="${blk##*$'\n'}"
}

REMOVE=0; STAGED=0; EMIT=0; REFRESH=0; VERIFY=0; ENSURE=0; REPOS=()
for a in "$@"; do
  case "$a" in
    --remove) REMOVE=1 ;;
    --staged) STAGED=1 ;;
    --refresh) REFRESH=1 ;;
    --emit-template) EMIT=1 ;;
    --verify) VERIFY=1 ;;
    --ensure) ENSURE=1 ;;
    --*) echo "未知选项：$a" >&2; exit 2 ;;
    *) REPOS+=("$a") ;;
  esac
done
if (( VERIFY + ENSURE + REMOVE + REFRESH + EMIT > 1 || (!EMIT && !${#REPOS[@]}) )); then
  echo "用法: $0 <repo-path>... [--staged] [--verify|--ensure|--remove|--refresh] | --emit-template" >&2
  exit 2
fi

shell_header() {
  local first
  IFS= read -r first < "$1" || return 1
  [[ "$first" =~ ^#![[:blank:]]*(/usr/bin/env[[:blank:]]+(ba)?sh|/(usr/)?bin/(ba)?sh([[:blank:]]+-[eu]+)?)$ ]]
}

# 无标记或恰好一对。缺尾标记时绝不能把原有脚本的后半段当成门禁删除。
valid_markers() {
  awk -v b="$2" -v e="$3" '
    index($0,b) { if ($0!=b || state!=0) exit 1; state=1 }
    index($0,e) { if ($0!=e || state!=1) exit 1; state=2 }
    END { if (state==1) exit 1 }
  ' "$1"
}

same_component() {
  [ -f "$1" ] && [ -s "$1" ] && { [ "$1" -ef "${GATE%/*}/$2" ] || cmp -s "$1" "${GATE%/*}/$2"; }
}

# 只读 Git 实际选择的入口，不执行仓库脚本。错误码固定，不输出私有路径或台账。
verify_entry() {
  local file="$1" expected="$2" block
  [ -f "$file" ] || { echo missing; return 1; }
  [ -x "$file" ] || { echo not_executable; return 1; }
  shell_header "$file" || { echo invalid_header; return 1; }
  bash -n "$file" || { echo invalid_syntax; return 1; }
  valid_markers "$file" "${expected%%$'\n'*}" "${expected##*$'\n'}" || { echo invalid_block; return 1; }
  # 前置 exit 等命令会令合法块不可达。只允许 shebang、注释和空行。
  block="$(awk -v begin="${expected%%$'\n'*}" -v end="${expected##*$'\n'}" '
    $0 == begin { found=1 }
    !found && !/^[[:space:]]*(#|$)/ { exit 1 }
    found { print; if ($0 == end) exit }
  ' "$file")" && [ "$block" = "$expected" ] || { echo invalid_block; return 1; }
}

verify_runtime() {
  local name="$1" script="$2" d scan runtime="${GIT_GUARD_HOME:-}"
  if [ -z "$runtime" ]; then
    for d in "$HOME/.agents/skills/git-guard" "$HOME/.pi/agent/skills/git-guard"; do
      if [ -x "$d/scripts/$script" ]; then runtime="$d"; break; fi
    done
  fi
  [ -n "$runtime" ] && [ -f "$runtime/scripts/$script" ] && [ -x "$runtime/scripts/$script" ] ||
    { echo runtime_missing; return 1; }
  same_component "$runtime/scripts/$script" "$script" || { echo runtime_mismatch; return 1; }
  scan="${PRIVACY_SCAN:-$runtime/scripts/scan_history.py}"
  # 委托只认可随附的实现。自定义门禁需单独核对，禁止在核验时运行。
  if [ "$name" = pre-push ] && [ -x tools/privacy-gate.sh ]; then
    same_component tools/privacy-gate.sh privacy-gate.sh || { echo delegate_unverified; return 1; }
    if [ -z "${PRIVACY_SCAN:-}" ]; then
      if [ -f tools/scan_history.py ]; then
        scan=tools/scan_history.py
      else
        for d in "${GIT_GUARD_HOME:-}" "$HOME/.agents/skills/git-guard" "$HOME/.pi/agent/skills/git-guard"; do
          if [ -n "$d" ] && [ -f "$d/scripts/scan_history.py" ]; then scan="$d/scripts/scan_history.py"; break; fi
        done
      fi
    fi
  fi
  [ -f "$scan" ] || { echo selftest_failed; return 1; }
  same_component "$scan" scan_history.py || { echo scanner_mismatch; return 1; }
  if [ "$name" = pre-push ]; then
    PRIVACY_SCAN="$scan" "$GATE" --selftest >&2 ||
      { echo selftest_failed; return 1; }
  fi
}

# 自动修复不接管用户脚本、共享目录、链接或工作树内的版本化 hook。
repair_entry() (
  local file="$1" expected="$2" dir tmp common prior=""
  dir="${file%/*}"
  if git config --get core.hooksPath >/dev/null; then return 1; fi
  common="$(git rev-parse --path-format=absolute --git-common-dir)" || return 1
  [ "$dir" = "$common/hooks" ] && [ ! -L "$dir" ] && [ ! -L "$file" ] || return 1
  if [ -e "$file" ]; then
    [ -f "$file" ] && [ "$(stat -c %h "$file")" = 1 ] || return 1
    prior="$(stat -c '%d:%i:%s:%z' "$file")" || return 1
    # 标准独立脚本只有 shebang 和一个完整门禁块。保留任何额外内容。
    valid_markers "$file" "${expected%%$'\n'*}" "${expected##*$'\n'}" || return 1
    awk -v b="${expected%%$'\n'*}" -v e="${expected##*$'\n'}" '
      NR==1 && $0!="#!/usr/bin/env bash" {exit 1}
      NR==2 && $0!=b {exit 1}
      NR==3 && !/^_GG=/ {exit 1}
      NR==4 && !/^\[ -n "\$_GG" \]/ {exit 1}
      NR==5 && !/^"\$_GG\/scripts\// {exit 1}
      END {if (NR!=6 || $0!=e) exit 1}
    ' "$file" || return 1
  fi
  mkdir -p "$dir" || return 1
  tmp="$(mktemp "$dir/.git-guard.XXXXXXXX")" || return 1
  trap 'rm -f -- "$tmp"' EXIT
  printf '#!/usr/bin/env bash\n%s\n' "$expected" > "$tmp" && chmod 755 "$tmp" || return 1
  verify_entry "$tmp" "$expected" >/dev/null || return 1
  if [ -n "$prior" ]; then
    [ "$(stat -c '%d:%i:%s:%z' "$file")" = "$prior" ] && mv -fT -- "$tmp" "$file"
  else
    ln -T -- "$tmp" "$file"
  fi
)

verify_hook() {
  local name="$1" expected="$2" file error
  file="$(git rev-parse --path-format=absolute --git-path "hooks/$name")" || { echo git_path; return 1; }
  if error="$(verify_entry "$file" "$expected")"; then
    verify_runtime "$name" "$3"
    return
  fi
  if [ "$ENSURE" != 1 ]; then echo "$error"; return 1; fi
  verify_runtime "$name" "$3" || return 1
  repair_entry "$file" "$expected" || { echo "$error"; return 1; }
  verify_entry "$file" "$expected" || return 1
  echo repaired
}

verify_repo() (
  local top reason repaired=false stage hooks
  [ "$1" != - ] && cd -- "$1" >/dev/null || { echo invalid_repo; return 1; }
  top="$(git rev-parse --show-toplevel)" && [ . -ef "$top" ] || { echo invalid_repo; return 1; }
  reason="$(verify_hook pre-push "$BLOCK" pre-push-privacy)" || { echo "$reason"; return 1; }
  if [ "$reason" = repaired ]; then repaired=true; fi
  if [ "$STAGED" = 1 ] || [ "$ENSURE" = 1 ]; then
    hooks="$(git rev-parse --path-format=absolute --git-path hooks)" || { echo git_path; return 1; }
    for stage in pre-commit commit-msg; do
      stage_block "$stage"
      if [ "$STAGED" = 0 ]; then
        [ -f "$hooks/$stage" ] && grep -qF "$mb" "$hooks/$stage" || continue
      fi
      reason="$(verify_hook "$stage" "$blk" "$component")" || { echo "$stage:$reason"; return 1; }
      if [ "$reason" = repaired ]; then repaired=true; fi
    done
  fi
  if [ "$repaired" = true ]; then echo repaired; fi
)

if [ "$VERIFY" = 1 ] || [ "$ENSURE" = 1 ]; then
  failed=0
  for i in "${!REPOS[@]}"; do
    if reason="$(verify_repo "${REPOS[i]}" 2>/dev/null)"; then ok=true; else ok=false; failed=1; fi
    printf '{"index":%d,"ok":%s,"reason":"%s"}\n' "$i" "$ok" "$reason"
  done
  exit "$failed"
fi
[ -x "$GATE" ] || { echo "✗ hook 本体缺失或不可执行：$GATE"; exit 2; }

# inject <file> <block> <mark-begin> —— 前置注入（幂等），返回 0=新装 1=已装 2=损坏
inject() {
  local file="$1" blk="$2" mb="$3" bk
  if [ -f "$file" ] && grep -qF "$mb" "$file"; then return 1; fi
  bk="$file.pre-install"
  [ -s "$file" ] && cp "$file" "$bk" || rm -f "$bk"
  if [ ! -s "$file" ]; then
    printf '#!/usr/bin/env bash\n%s\n' "$blk" > "$file"
  elif head -1 "$file" | grep -q '^#!'; then
    { head -1 "$file"; echo; printf '%s\n' "$blk"; tail -n +2 "$file"; } > "$file.new"
    mv "$file.new" "$file"
  else
    { printf '%s\n' "$blk"; cat "$file"; } > "$file.new"
    mv "$file.new" "$file"
  fi
  chmod +x "$file"
  if ! bash -n "$file" 2>/dev/null; then
    echo "✗ 注入后语法损坏，已回滚：$file"
    [ -f "$bk" ] && cp "$bk" "$file" || rm -f "$file"
    rm -f "$bk"; return 2
  fi
  rm -f "$bk"; return 0
}

# strip <file> <mark-begin> <mark-end> —— 按标记移除块
strip() {
  local file="$1" mb="$2" me="$3" perm
  [ -f "$file" ] && grep -qF "$mb" "$file" || return 1
  perm="$(stat -c %a "$file")"   # mv 新文件会丢执行位，git 对不可执行 hook 静默跳过
  awk -v b="$mb" -v e="$me" '$0==b{skip=1;next} $0==e{skip=0;next} !skip' \
    "$file" > "$file.tmp" && mv "$file.tmp" "$file"; chmod "$perm" "$file"
  return 0
}

# refresh <file> <block> <mark-begin> <mark-end> —— 原位替换已存在的块，其余行与位置不动
#   返回 0=已替换 1=无此块（交给 inject） 2=替换后语法损坏（已回滚）
refresh() {
  local file="$1" blk="$2" mb="$3" me="$4" bk="$1.pre-refresh" bf perm
  [ -f "$file" ] && grep -qF "$mb" "$file" || return 1
  bf="$(mktemp)"; printf '%s\n' "$blk" > "$bf"
  cp "$file" "$bk"; perm="$(stat -c %a "$file")"
  awk -v b="$mb" -v e="$me" -v f="$bf" '
    $0==b { while ((getline l < f) > 0) print l; skip=1; next }
    $0==e { skip=0; next }
    !skip' "$file" > "$file.tmp" && mv "$file.tmp" "$file"; chmod "$perm" "$file"
  rm -f "$bf"
  if ! bash -n "$file" 2>/dev/null; then
    echo "✗ 刷新后语法损坏，已回滚：$file"; cp "$bk" "$file"; rm -f "$bk"; return 2
  fi
  rm -f "$bk"; return 0
}

# --emit-template：从当前块定义重新生成 ~/.git-template/hooks（防模板漂移）
if [ "$EMIT" = 1 ]; then
  TD="${GIT_TEMPLATE_DIR:-$HOME/.git-template}"
  mkdir -p "$TD/hooks"
  printf '#!/usr/bin/env bash\n%s\n' "$BLOCK" > "$TD/hooks/pre-push"
  printf '#!/usr/bin/env bash\n%s\n' "$SBLOCK" > "$TD/hooks/pre-commit"
  printf '#!/usr/bin/env bash\n%s\n' "$MBLOCK" > "$TD/hooks/commit-msg"
  chmod +x "$TD/hooks/pre-push" "$TD/hooks/pre-commit" "$TD/hooks/commit-msg"
  echo "✓ 模板已重新生成：$TD/hooks（pre-push/pre-commit/commit-msg）"
  exit 0
fi

FAILED=0
for r in "${REPOS[@]}"; do
  if [ ! -e "$r" ]; then echo "✗ 路径不存在：$r"; FAILED=1; continue; fi
  r2="$(canon_path "$r")" || { echo "✗ 无法解析路径：$r"; FAILED=1; continue; }
  r="$r2"
  if [ "$(git -C "$r" rev-parse --is-bare-repository 2>/dev/null || true)" = "true" ]; then
    echo "✗ bare 仓无 pre-push 语义（它是被推方）：$r"; FAILED=1; continue
  fi
  top="$(git -C "$r" rev-parse --show-toplevel 2>/dev/null || true)"
  if [ -z "$top" ]; then echo "✗ 非 git 仓库：$r"; FAILED=1; continue; fi
  if [ "$(canon_path "$top" 2>/dev/null || printf '%s' "$top")" != "$r" ]; then
    echo "✗ 不是 git 仓库根目录：$r（位于 $top 内）——请传入仓库根"; FAILED=1; continue
  fi
  if [ -f "$r/.git" ]; then
    gd="$(git -C "$r" rev-parse --absolute-git-dir 2>/dev/null || true)"
    cd_raw="$(git -C "$r" rev-parse --git-common-dir 2>/dev/null || true)"
    case "$cd_raw" in /*|[A-Za-z]:[\\/]*) ;; *) [ -n "$cd_raw" ] && cd_raw="$r/$cd_raw" ;; esac
    cd_real="$(canon_path "$cd_raw" 2>/dev/null || true)"
    gd_real="$(canon_path "$gd" 2>/dev/null || printf '%s' "$gd")"
    if [ -n "$gd_real" ] && [ -n "$cd_real" ] && [ "$gd_real" != "$cd_real" ]; then
      main_wt="$(git -C "$r" worktree list --porcelain 2>/dev/null | sed -n 's/^worktree //p' | head -1)" || true
      if [ -z "$main_wt" ] || [ "$(git -C "$main_wt" rev-parse --is-bare-repository 2>/dev/null || true)" = "true" ]; then
        echo "✗ linked worktree 的主仓为 bare（hooks 目录：${cd_real}/hooks）——不支持"
        FAILED=1; continue
      fi
      hp_wt="$(git -C "$r" config --path core.hooksPath || true)"
      if [ "$REMOVE" != 1 ]; then
        case "$hp_wt" in
          ""|/*|[A-Za-z]:[\\/]*) ;;
          *)
            echo "✗ linked worktree + 相对 core.hooksPath=$hp_wt：相对路径按各工作区根解析，注入块不会共享"
            FAILED=1; continue ;;
        esac
      fi
      echo "· linked worktree：$r（主仓 $main_wt）"
    else
      echo "✗ .git 为文件（子模块/独立 gitdir）——请对该仓库自己的 hooks 安装：${gd:-$cd_raw}/hooks"
      FAILED=1; continue
    fi
  fi
  hookdir="$(git -C "$r" rev-parse --path-format=absolute --git-path hooks)" ||
    { echo "✗ 无法解析 hooks 目录：$r" >&2; FAILED=1; continue; }
  case "$hookdir" in /*|[A-Za-z]:[\\/]*) ;; *) echo "✗ hooks 目录不是绝对路径" >&2; FAILED=1; continue ;; esac
  f="$hookdir/pre-push"; cf="$hookdir/pre-commit"

  stages=(pre-push)
  if [ "$STAGED" = 1 ] || [ "$REMOVE" = 1 ]; then stages+=(pre-commit commit-msg); fi
  # 先检查所有将要改动的入口，避免后面的 hook 不兼容时留下半套改动。
  for stage in "${stages[@]}"; do
    file="$hookdir/$stage"
    if [ -L "$file" ] || { [ -e "$file" ] && [ ! -f "$file" ]; }; then
      echo "✗ $stage 不是普通文件" >&2; FAILED=1; continue 2
    fi
    [ -s "$file" ] || continue
    if [ "$REMOVE" = 0 ] && ! shell_header "$file"; then
      echo "✗ $stage: invalid_header" >&2; FAILED=1; continue 2
    fi
    stage_block "$stage"
    if ! valid_markers "$file" "$mb" "$me"; then
      echo "✗ $stage: invalid_block" >&2; FAILED=1; continue 2
    fi
  done

  if [ "$REMOVE" = 1 ]; then
    r1=0; strip "$f" "$MARK_BEGIN" "$MARK_END" || r1=$?
    r2=0; strip "$cf" "$SMARK_BEGIN" "$SMARK_END" || r2=$?
    r3=0; strip "$hookdir/commit-msg" "$MMARK_BEGIN" "$MMARK_END" || r3=$?
    if [ "$r1" = 0 ] || [ "$r2" = 0 ] || [ "$r3" = 0 ]; then
      echo "✓ 已移除门禁块：$r"
    else
      echo "· 无门禁块，跳过：$r"
    fi
    continue
  fi

  mkdir -p "$hookdir"
  for stage in "${stages[@]}"; do
    stage_block "$stage"
    rc=1
    if [ "$REFRESH" = 1 ]; then rc=0; refresh "$hookdir/$stage" "$blk" "$mb" "$me" || rc=$?; fi
    if [ "$rc" = 1 ]; then rc=0; inject "$hookdir/$stage" "$blk" "$mb" || rc=$?; fi
    if [ "$rc" -gt 1 ]; then FAILED=1; continue 2; fi
  done
  if reason="$(verify_repo "$r" 2>/dev/null)"; then
    echo "✓ 门禁部署核验通过：$r"
  else
    echo "✗ 门禁部署核验失败：$r（$reason）" >&2
    FAILED=1
  fi
done

exit $FAILED
