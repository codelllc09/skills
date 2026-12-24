#!/usr/bin/env bash
# mirror.sh — 本地裸镜像（历史改写类事故的唯一非自律防线）
#
# 安装：cp 到 <repo>/tools/ 下，chmod +x，然后
#   ./tools/mirror.sh init
#   git config core.hooksPath tools/hooks     # hooks/post-commit 会自动 sync
#
# 子命令：init | sync | status | backfill | restore <空目录>
#
# 设计要点（每条都是踩过的坑，详见 SKILL 的 references/incidents.md）：
#   1. 推 refs/snapshots/<时间>-<sha8>，只增不删；**不用 push --mirror**
#      （mirror 会把镜像 ref 一起覆盖，改写清零后镜像跟着清零）
#   2. 同时推 refs/heads/main 供 clone 直接可用；clone 默认不拷自定义 ref
#   3. 裸库 HEAD 必须 symbolic-ref 到实际分支，否则 clone 得到空工作树
#   4. push 必须绕过钩子（否则 pre-push 的「镜像是否覆盖 HEAD」电池会死锁）
set -uo pipefail

ROOT="$(git -C "$(dirname "$0")" rev-parse --show-toplevel 2>/dev/null)" || {
  echo "mirror.sh 必須放在倉庫內（建議 <repo>/tools/）" >&2; exit 1; }
# linked worktree 与主仓共用同一个镜像（按主仓目录名命名，避免每个 worktree 各建一份）
MAIN_WT="$(git -C "$ROOT" worktree list --porcelain 2>/dev/null | sed -n 's/^worktree //p' | head -1)" || true
NAME="$(basename "${MAIN_WT:-$ROOT}")"
M="${HARDEN_MIRROR:-$HOME/backups/$NAME.git}"
BRANCH="${HARDEN_BRANCH:-$(git -C "$ROOT" rev-parse --abbrev-ref HEAD 2>/dev/null || echo main)}"

say() { printf '\033[36m%s\033[0m\n' "$*"; }
ok()  { printf '\033[32m✓ %s\033[0m\n' "$*"; }
bad() { printf '\033[31m✗ %s\033[0m\n' "$*" >&2; }

sync_one() {
  [ -d "$M" ] || { bad "未建鏡像（$M）——先跑 mirror.sh init"; return 1; }
  local head; head="$(git -C "$ROOT" rev-parse HEAD 2>/dev/null)" \
    || { bad "仓库还没有提交（HEAD 不可解析），跳过同步"; return 0; }
  local ref="refs/snapshots/$(date '+%Y%m%d-%H%M%S')-${head:0:8}"
  # 除 HEAD 外還要保住 tag／notes／stash——`git push HEAD` 一个都不带。
  # 事故后最想要的往往是 tag（「已知良好点」），最容易丢的是 stash。
  local extra=() r
  while IFS= read -r r; do
    [ -n "$r" ] && extra+=("+$r:$r")
  done < <(git -C "$ROOT" for-each-ref --format='%(refname)' refs/tags refs/notes 2>/dev/null)
  # refs/stash 是 "funny ref"，远端拒绝直接更新——改存到 refs/archive/stash-<ts>，
  # 顺便变成「每次同步一份」的只增存档，比反复覆盖同一条 stash 更安全。
  if git -C "$ROOT" for-each-ref refs/stash 2>/dev/null | grep -q .; then
    extra+=("+refs/stash:refs/archive/stash-$(date '+%Y%m%d-%H%M%S')")
  fi

  if ! git -C "$ROOT" -c core.hooksPath=/dev/null push --quiet --force "$M" \
      "HEAD:refs/heads/$BRANCH" "HEAD:$ref" ${extra[@]+"${extra[@]}"} 2>/dev/null; then
    echo "⚠ 鏡像同步失敗（$M）" >&2; return 1
  fi
  if [ -n "${MAIN_WT:-}" ] && [ "$(realpath "$ROOT" 2>/dev/null || echo "$ROOT")" = "$(realpath "$MAIN_WT" 2>/dev/null || echo "$MAIN_WT")" ]; then
    [ "$(git -C "$M" symbolic-ref --quiet HEAD 2>/dev/null)" = "refs/heads/$BRANCH" ] \
      || git -C "$M" symbolic-ref HEAD "refs/heads/$BRANCH" 2>/dev/null || true
  fi
  return 0
}

cmd_init() {
  [ -d "$M" ] && { echo "鏡像已存在：$M"; sync_one; return $?; }
  mkdir -p "$(dirname "$M")" || return 1
  git init --quiet --bare "$M" || return 1
  local orig_root="$ROOT" orig_branch="$BRANCH" head_root="$ROOT" head_branch="$BRANCH"
  if [ -n "${MAIN_WT:-}" ] && [ "$(realpath "$ROOT" 2>/dev/null || echo "$ROOT")" != "$(realpath "$MAIN_WT" 2>/dev/null || echo "$MAIN_WT")" ]; then
    # 从 linked worktree 初始化：先用主仓 HEAD/分支建默认分支，再补推当前 worktree
    head_root="$MAIN_WT"
    head_branch="$(git -C "$MAIN_WT" rev-parse --abbrev-ref HEAD 2>/dev/null || echo main)"
  fi
  git -C "$M" symbolic-ref HEAD "refs/heads/$head_branch" \
    || { bad "裸庫 HEAD 設置失敗（refs/heads/$head_branch）"; return 1; }   # 不設這個，clone 得空樹
  ok "已建裸鏡像：$M"
  ROOT="$head_root"; BRANCH="$head_branch"
  if ! sync_one; then ROOT="$orig_root"; BRANCH="$orig_branch"; return 1; fi
  ROOT="$orig_root"; BRANCH="$orig_branch"
  if [ "$head_root" != "$orig_root" ]; then
    sync_one || return 1
  fi
  return 0
}

cmd_status() {
  [ -d "$M" ] || { bad "未建鏡像（$M）——跑 mirror.sh init"; return 1; }
  local head n; head="$(git -C "$ROOT" rev-parse HEAD 2>/dev/null || echo '')"
  n="$(git -C "$M" for-each-ref refs/snapshots | wc -l)"
  echo "鏡像：$M"; echo "快照 ref：$n"
  if [ -n "$head" ] && git -C "$M" cat-file -e "$head^{commit}" 2>/dev/null; then
    ok "HEAD ${head:0:9} 在鏡像中"
  else
    bad "HEAD ${head:0:9} 不在鏡像中——立即 mirror.sh sync"; return 1
  fi
}

cmd_backfill() {
  [ -d "$M" ] || { bad "未建鏡像：$M"; return 1; }
  local have n=0 c ts
  have="$(git -C "$M" for-each-ref --format='%(objectname)' refs/snapshots | cut -c1-40 | sort -u)"
  for c in $(git -C "$ROOT" rev-list HEAD); do
    printf '%s\n' "$have" | grep -qx "$c" && continue
    ts="$(git -C "$ROOT" log -1 --format=%cd --date=format:'%Y%m%d-%H%M%S' "$c")"
    git -C "$ROOT" -c core.hooksPath=/dev/null push --quiet --force "$M" \
        "$c:refs/snapshots/${ts}-${c:0:8}" 2>/dev/null && n=$((n+1))
  done
  ok "已補 $n 個缺失的快照 ref（共 $(git -C "$ROOT" rev-list HEAD --count) 個提交）"
}

cmd_restore() {
  local dest="${1:-}"
  [ -n "$dest" ] || { echo "用法：mirror.sh restore <空目錄>" >&2; return 2; }
  [ -e "$dest" ] && [ -n "$(ls -A "$dest" 2>/dev/null)" ] && { bad "目錄非空：$dest"; return 1; }
  git clone --quiet "$M" "$dest" || { bad "clone 失敗"; return 1; }
  local tip; tip="$(git -C "$dest" rev-parse HEAD 2>/dev/null)"
  ok "已還原到 $dest（HEAD ${tip:0:9}）"
  echo "  取更早的點：git -C $dest fetch origin '+refs/snapshots/*:refs/snapshots/*'"
}

case "${1:-}" in
  init) cmd_init ;;
  sync) if sync_one; then ok "已同步"; else bad "同步失敗（$M）"; exit 1; fi ;;
  status) cmd_status ;;
  backfill) cmd_backfill ;;
  restore) shift; cmd_restore "$@" ;;
  *) sed -n '2,18p' "$0" | sed 's/^# \{0,1\}//' ;;
esac
