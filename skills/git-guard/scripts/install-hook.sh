#!/usr/bin/env bash
# install-hook.sh — 把 privacy-gate 注入仓库的 pre-push（幂等；--remove 干净移除）
#
# 用法：install-hook.sh <repo-path>... [--staged] [--remove] [--refresh]
#   --staged  额外装 pre-commit 暂存区层（commit 前扫暂存区，更早拦截）
#   --refresh 已存在的块原位替换为当前定义（其余行不动，仓级 PRIVACY_CFG 行位置不变）
# 块内不写死 git-guard 位置：$GIT_GUARD_HOME → ~/.agents/skills/git-guard → ~/.pi/agent/skills/git-guard，
#   都找不到即拦（fail-closed，与扫描器同纪律）
# 兼容两种布局：
#   无 core.hooksPath      → .git/hooks/pre-push（本机私有策略，不入版本库）
#   有 core.hooksPath      → 该路径下的 pre-push（相对路径按仓库根解析）
# 注入位置：shebang 之后、原有内容之前——原有脚本中段的 exit 0 不会短路门禁。
set -euo pipefail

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

REMOVE=0; STAGED=0; EMIT=0; REFRESH=0; REPOS=()
for a in "$@"; do
  case "$a" in
    --remove) REMOVE=1 ;;
    --staged) STAGED=1 ;;
    --refresh) REFRESH=1 ;;
    --emit-template) EMIT=1 ;;
    *) REPOS+=("$a") ;;
  esac
done
[ "$EMIT" = 1 ] || [ "${#REPOS[@]}" -gt 0 ] || { echo "用法: $0 <repo-path>... [--staged] [--remove] [--refresh] | --emit-template 重建 git 模板"; exit 2; }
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
      r2="$(canon_path "$main_wt")" || { echo "✗ 无法解析主仓路径：$main_wt"; FAILED=1; continue; }
      hp_wt="$(git -C "$r" config core.hooksPath || true)"
      if [ "$REMOVE" != 1 ]; then
        case "$hp_wt" in
          ""|/*|[A-Za-z]:[\\/]*) ;;
          *)
            has_old=0
            if [ "$REFRESH" = 1 ]; then
              grep -qF "$MARK_BEGIN" "$r2/$hp_wt/pre-push" 2>/dev/null && has_old=1
              if [ "$STAGED" = 1 ]; then
                grep -qF "$SMARK_BEGIN" "$r2/$hp_wt/pre-commit" 2>/dev/null || has_old=0
                grep -qF "$MMARK_BEGIN" "$r2/$hp_wt/commit-msg" 2>/dev/null || has_old=0
              fi
            fi
            if [ "$has_old" != 1 ]; then
              echo "✗ linked worktree + 相对 core.hooksPath=$hp_wt：相对路径按各工作区根解析，注入块不会共享——请改用绝对 hooksPath 或 .git/hooks"
              FAILED=1; continue
            fi ;;
        esac
      fi
      echo "· linked worktree：$r → hooks 与主仓共享，改对主仓安装：$r2"
      r="$r2"
    else
      echo "✗ .git 为文件（子模块/独立 gitdir）——请对该仓库自己的 hooks 安装：${gd:-$cd_raw}/hooks"
      FAILED=1; continue
    fi
  fi
  hp="$(git -C "$r" config core.hooksPath || true)"
  if [ -n "$hp" ]; then
    case "$hp" in /*|[A-Za-z]:[\\/]*) hookdir="$hp" ;; *) hookdir="$r/$hp" ;; esac
    mode="hooksPath=$hp"
  else
    hookdir="$r/.git/hooks"; mode=".git/hooks"
  fi
  mkdir -p "$hookdir"
  f="$hookdir/pre-push"; cf="$hookdir/pre-commit"

  if [ "$REMOVE" = 1 ]; then
    r1=0; strip "$f" "$MARK_BEGIN" "$MARK_END" || r1=$?
    r2=0; strip "$cf" "$SMARK_BEGIN" "$SMARK_END" || r2=$?
    r3=0; strip "$hookdir/commit-msg" "$MMARK_BEGIN" "$MMARK_END" || r3=$?
    if [ "$r1" = 0 ] || [ "$r2" = 0 ] || [ "$r3" = 0 ]; then
      echo "✓ 已移除门禁块：$r（$mode）"
    else
      echo "· 无门禁块，跳过：$r"
    fi
    continue
  fi

  # pre-push 层
  rc=1; if [ "$REFRESH" = 1 ]; then rc=0; refresh "$f" "$BLOCK" "$MARK_BEGIN" "$MARK_END" || rc=$?; fi
  [ "$rc" = 1 ] && { rc=0; inject "$f" "$BLOCK" "$MARK_BEGIN" || rc=$?; }
  case "$rc" in
    0) if ! out="$($GATE --selftest 2>&1)"; then
         echo "⚠ 已注入但组件自检未全绿：$r"; echo "$out" | sed 's/^/    /'
       else
         echo "✓ 已就位：$r（$mode，自检全绿）"
       fi ;;
    1) echo "· 已装，跳过：$r（$mode）" ;;
    *) FAILED=1 ;;
  esac

  # pre-commit 暂存区层（--staged）
  if [ "$STAGED" = 1 ]; then
    rc=1; if [ "$REFRESH" = 1 ]; then rc=0; refresh "$cf" "$SBLOCK" "$SMARK_BEGIN" "$SMARK_END" || rc=$?; fi
    [ "$rc" = 1 ] && { rc=0; inject "$cf" "$SBLOCK" "$SMARK_BEGIN" || rc=$?; }
    case "$rc" in
      0) echo "✓ staged 已就位：$r（pre-commit 暂存区层）" ;;
      1) echo "· staged 已装，跳过：$r" ;;
      *) FAILED=1 ;;
    esac
    mf="$hookdir/commit-msg"
    rc=1; if [ "$REFRESH" = 1 ]; then rc=0; refresh "$mf" "$MBLOCK" "$MMARK_BEGIN" "$MMARK_END" || rc=$?; fi
    [ "$rc" = 1 ] && { rc=0; inject "$mf" "$MBLOCK" "$MMARK_BEGIN" || rc=$?; }
    case "$rc" in
      0) echo "✓ msg 已就位：$r（commit-msg 提交信息层）" ;;
      1) echo "· msg 已装，跳过：$r" ;;
      *) FAILED=1 ;;
    esac
  fi
done

exit $FAILED
