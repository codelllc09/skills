#!/usr/bin/env bash
# privacy-gate.sh — push 前的隐私门禁（git-guard 的仓内特化门禁）
#
# 装法：放到 <repo>/tools/，pre-push 里调用（见 SKILL 的 references/layers.md#2）
# 用法：./privacy-gate.sh [--list]
# 退出码：0 通过；1 有未放行的命中
#
# 白名单 <repo>/tools/privacy-allow.txt 格式（**不存明文 token**）：
#   kind <TAB> 路径子串 <TAB> match 的 sha256 前12位 <TAB> 理由
#
# 为什么这样设计：清单需要「指名道姓」，而指名道姓本身就是披露——
# 黑名单等于断言「这些串是我的身份串」（incidents #17）。故只存哈希前缀。
set -uo pipefail
case "${OSTYPE:-}" in msys*|cygwin*) export PYTHONUTF8="${PYTHONUTF8:-1}" ;; esac

PY="${PRIVACY_PY:-}"
if [ -z "$PY" ]; then
  for cand in python3 python py; do
    if command -v "$cand" >/dev/null 2>&1 && "$cand" -c 'import sys' >/dev/null 2>&1; then PY="$cand"; break; fi
  done
fi

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
ALLOW="$ROOT/tools/privacy-allow.txt"
# 扫描器解析：同目录（随 skill 部署）优先，回退 git-guard 绝对路径（复制到目标仓 tools/ 的场景）；都缺 → 拒绝放行
SCAN="${PRIVACY_SCAN:-}"
if [ -z "$SCAN" ]; then
  SELF_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
  if [ -f "$SELF_DIR/scan_history.py" ]; then SCAN="$SELF_DIR/scan_history.py"
  else  # 回退：$GIT_GUARD_HOME → ~/.agents/skills → ~/.pi/agent/skills
    for d in "${GIT_GUARD_HOME:-}" "$HOME/.agents/skills/git-guard" "$HOME/.pi/agent/skills/git-guard"; do
      [ -n "$d" ] && [ -f "$d/scripts/scan_history.py" ] && { SCAN="$d/scripts/scan_history.py"; break; }
    done
  fi
fi
[ -f "$SCAN" ] || { echo "✗ privacy-gate: 扫描器缺失（同目录与 git-guard 均未找到），拒绝放行"; exit 1; }
[ "${1:-}" = "--list" ] && { [ -f "$ALLOW" ] && cat "$ALLOW" || echo "（无白名单）"; exit 0; }
[ -n "$PY" ] || { echo "✗ privacy-gate: 找不到可用的 Python（python3/python/py）"; exit 1; }

cd "$ROOT" || exit 1
JSON="$(mktemp)"; trap 'rm -f "$JSON"' EXIT
"$PY" "$SCAN" . --config "${PRIVACY_CFG:-$HOME/.pi/agent/privacy-scan.json}" --json >"$JSON" 2>/dev/null
SRC=$?
# 退出码 0=零发现 1=有发现（均继续走白名单过滤）；2=环境错 → fail-closed
[ "$SRC" -le 1 ] || { echo "✗ privacy-gate: 扫描器运行失败（rc=$SRC）"; exit 1; }

"$PY" - "$JSON" "$ALLOW" <<'PY'
import hashlib, json, sys
findings = json.load(open(sys.argv[1], encoding='utf-8')).get('findings', [])
allow = []
try:
    for ln in open(sys.argv[2], encoding='utf-8'):
        ln = ln.strip()
        if ln and not ln.startswith('#'):
            p = ln.split('\t')
            if len(p) >= 3: allow.append(tuple(p[:3]))
except FileNotFoundError:
    pass
h = lambda s: hashlib.sha256(s.encode('utf-8')).hexdigest()[:12]
ok = lambda f: any(f['kind'] == k and sub in f['where'] and h(f['match']) == d
                   for k, sub, d in allow)
bad = [f for f in findings if not ok(f)]
if not bad:
    print(f'✓ 隐私门禁：{len(findings)} 条命中全部在白名单内（{len(allow)} 条规则）')
    sys.exit(0)
print(f'✗ 隐私门禁：{len(bad)} 条未放行（共 {len(findings)} 条）')
seen = set()
for f in bad:
    k = (f['kind'], f['match'], f['where'])
    if k in seen: continue
    seen.add(k)
    print(f"  [{f['sev'].upper()}] {f['kind']:<10} {f['match']:<24} @ {f['where']}")
print('\n  处置：① 改代码消除（首选）；② 确属误报 → 报告判断与理由，经用户确认后才写入白名单（只写哈希前缀，勿写明文）')
for f in bad[:3]:
    print(f"     {f['kind']}\t{f['where'].split(':',1)[-1]}\t{h(f['match'])}\t<理由>")
sys.exit(1)
PY
