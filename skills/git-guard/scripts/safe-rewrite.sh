#!/usr/bin/env bash
# safe-rewrite.sh — 历史改写守卫（任何破坏性 git 命令的外壳）
#
# 病根：闯祸的不是 filter-repo 本身，是**程序生成的输入为空**。
#   ALLP=$(git log --all --name-only --format= | sort -u | grep -E '...')   # 返回空
#   git filter-repo --invert-paths --paths-from-file <(echo "$ALLP" | sed 's/^/literal:/')
#   → 产出一行 "literal:" → 空路径匹配一切 → 配 --invert-paths = 删光整库
#
# 用法：
#   ./safe-rewrite.sh -- <命令...>
#   ./safe-rewrite.sh --note "为什么要改写" -- git filter-repo --invert-paths --paths-from-file /tmp/p.txt --force
#   ./safe-rewrite.sh --allow-dirty -- <命令...>
#
# 五道关：工作区洁净 → 镜像覆盖 HEAD → 时间戳 bundle → 路徑清单四类校验 → 事后非空判定
set -uo pipefail
case "${OSTYPE:-}" in msys*|cygwin*) export PYTHONUTF8="${PYTHONUTF8:-1}" ;; esac

PY="${PRIVACY_PY:-}"
if [ -z "$PY" ]; then
  for cand in python3 python py; do
    if command -v "$cand" >/dev/null 2>&1 && "$cand" -c 'import sys' >/dev/null 2>&1; then PY="$cand"; break; fi
  done
fi

ROOT="$(git rev-parse --show-toplevel 2>/dev/null)" || { echo "不在 git 仓库内"; exit 1; }
[ -n "$PY" ] || { echo "✗ 找不到可用的 Python（python3/python/py），中止"; exit 1; }
cd "$ROOT" || exit 1
MIRROR="$ROOT/tools/mirror.sh"

ALLOW_DIRTY=0; NOTE="（未注明）"; ARGS=()
while [ $# -gt 0 ]; do
  case "$1" in
    --allow-dirty) ALLOW_DIRTY=1; shift ;;
    --note) NOTE="$2"; shift 2 ;;
    --) shift; ARGS=("$@"); break ;;
    *) ARGS+=("$1"); shift ;;
  esac
done
[ ${#ARGS[@]} -gt 0 ] || { sed -n '2,20p' "$0" | sed 's/^# \{0,1\}//'; exit 2; }

say() { printf '\033[36m%s\033[0m\n' "$*"; }
ok()  { printf '\033[32m✓ %s\033[0m\n' "$*"; }
bad() { printf '\033[31m✗ %s\033[0m\n' "$*" >&2; }

say "① 工作区状态"
D="$(git status --porcelain | wc -l)"
if [ "$D" -gt 0 ] && [ "$ALLOW_DIRTY" = 0 ]; then
  bad "工作区有 $D 处未提交改动：改写后无法区分「原本就有」还是「改写造成」"
  echo "  先提交，或加 --allow-dirty 明确承担风险。"; exit 1
fi
[ "$D" -gt 0 ] && echo "⚠ 有 $D 处未提交改动（--allow-dirty 放行）" || ok "洁净"

say "② 镜像覆盖"
if [ -x "$MIRROR" ]; then
  "$MIRROR" status >/tmp/sw-mirror.log 2>&1 || { bad "镜像未覆盖 HEAD——先补同步"; sed 's/^/  /' /tmp/sw-mirror.log; "$MIRROR" sync; }
  ok "镜像已覆盖 HEAD"
else
  echo "− 未装 mirror.sh，跳过（建议装上：它是不依赖自律的那一层）"
fi

say "③ 时间戳 bundle"
BD="$HOME/backups/pre-rewrite/$(basename "$ROOT")"
mkdir -p "$BD"
BUNDLE="$BD/pre-rewrite-$(date '+%Y%m%d-%H%M%S').bundle"
git bundle create "$BUNDLE" --all --quiet || { bad "bundle 失败，中止"; exit 1; }
ok "$(basename "$BUNDLE")（$(du -h "$BUNDLE" | cut -f1)）"
B_COMMITS="$(git rev-list --all --count)"; B_FILES="$(git ls-files | wc -l)"
echo "  改写前：$B_COMMITS 个提交｜$B_FILES 个跟蹤文件"

say "④ 路徑清单校验"
"$PY" - "$ROOT" "${ARGS[@]}" <<'PY'
import os, subprocess, sys
root, argv = sys.argv[1], sys.argv[2:]
files, i = [], 0
while i < len(argv):
    a = argv[i]
    if a in ('--paths-from-file',) and i + 1 < len(argv):
        files.append(argv[i + 1]); i += 2; continue
    if a.startswith('--paths-from-file='):
        files.append(a.split('=', 1)[1])
    i += 1
if not files:
    print('  （本命令无路徑清单参数，跳过）'); sys.exit(0)
fatal = False
for path in files:
    if not os.path.exists(path):
        print(f'  ✗ 文件不存在：{path}'); fatal = True; continue
    entries = [l.strip() for l in open(path, encoding='utf-8', errors='replace')
               if l.strip() and not l.strip().startswith('#')]
    if not entries:
        print(f'  ✗ {path}：**空清单**——这正是删库事故的形状，拒绝执行'); fatal = True; continue
    hollow = [e for e in entries
              if e in ('literal:', 'glob:', 'regex:')
              or (':' in e and e.split(':', 1)[0] in ('literal', 'glob', 'regex')
                  and not e.split(':', 1)[1].strip())]
    if hollow:
        print(f'  ✗ {path}：含空模式 {hollow[:3]}——空路径匹配一切，拒绝执行'); fatal = True; continue
    lits = [e.split(':', 1)[1].strip() for e in entries if e.startswith('literal:') and ':' in e]
    if lits and len(lits) == len(entries):
        exist = set(subprocess.run(['git', '-C', root, 'log', '--all', '--name-only',
                                    '--format='], capture_output=True, text=True).stdout.splitlines())
        miss = [p for p in lits if p not in exist]
        if len(miss) == len(lits):
            print(f'  ✗ {path}：{len(lits)} 条路径在历史中**全部不存在**——配 --invert-paths 等于删光，拒绝执行')
            fatal = True; continue
        if miss:
            print(f'  ⚠ {path}：{len(miss)}/{len(lits)} 条不存在（多半是笔误）：{miss[:3]}')
    print(f'  ✓ {path}：{len(entries)} 条有效项')
sys.exit(1 if fatal else 0)
PY
[ $? -eq 0 ] || { bad "路徑清单校验未过，已中止（未执行任何改写）"; exit 1; }

say "⑤ 执行"
echo "  说明：$NOTE"; echo "  命令：${ARGS[*]}"; echo
"${ARGS[@]}"; RC=$?
echo
say "⑥ 事后判定"
A_COMMITS="$(git rev-list --all --count 2>/dev/null || echo 0)"
A_FILES="$(git ls-files 2>/dev/null | wc -l)"
echo "  改写后：$A_COMMITS 个提交｜$A_FILES 个跟蹤文件"
if [ "$A_COMMITS" -eq 0 ] || [ "$A_FILES" -eq 0 ]; then
  bad "仓库已空——判定为灾难（命令 exit=$RC）"
  cat <<EOF

  还原（任选其一）：
    A. 自改写前 bundle
         mkdir -p $ROOT.recover && cd $ROOT.recover
         git clone $BUNDLE .
    B. 自独立镜像
         $MIRROR restore $ROOT.recover
EOF
  exit 1
fi
ok "仓库非空（提交 $A_COMMITS、文件 $A_FILES），命令 exit=$RC"
exit "$RC"
