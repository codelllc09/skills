# 全量扫描与登记（两轮流程）

目标：敏感信息（真实姓名、内网主机、cookies、token、私人邮箱、路径）**不随 push 离开本机**——
blob、提交信息、作者身份、tag、悬空对象，一个都不放过。适用于任何仓库。

触发：hook 拦下的「未登记仓 / 未登记远端」、新仓库首次 push、增量扫描有发现、用户点名。

## 0. 配置

身份串、放行清单、各仓库验证记录在 `~/.pi/agent/privacy-scan.json`
（`repos.<name> = {path, lastVerified, remotes, note}`）。
**该文件含敏感字符串，永远不进任何仓库。** 扫描发现新敏感串 → 回写配置 identityRegex。

## 1. 例行门禁与手动等价

例行 push 门禁由 pre-push hook 自动执行（部署见 SKILL.md 速查）：
已登记仓 + 已登记远端 → 增量（hook 从 ref 对取范围）；新 ref 或远端旧 SHA 不在本地对象库 → 全量；
零发现放行并自动回写 `lastVerified`。无 hook 的仓库手动等价：
`python3 <skill>/scripts/scan_history.py <repo> --push`（Windows 用 `python`，下同）。

## 2. 全量流程（至少两轮，轮 2 起必须零发现）

**轮 1（发现与清洗）**
1. 跑扫描器：`python3 <skill>/scripts/scan_history.py <repo>`（Windows 用 `python`；六维：历史 blob、提交信息、
   作者/提交者身份、悬空对象、ignored-in-history、工作树；退出码非 0 = 有发现）
2. 补盲区（扫描器做不了的）：
   `git log --all --oneline --grep='neutralize\|redact\|strip\|scrub\|secret\|cookie\|token\|脱敏'`
   ——历史上"脱敏"提交的 diff **暴露当初删掉了什么**，这是最可靠的身份串情报源
   （2026-11-01 pi-hear 实战：靠它发现 ssh 别名里的真人名）
3. 处置表（配方见 [rewrite.md](rewrite.md)）：字符串→replace-text；作者身份→mailmap；
   **曾提交后又被 ignore 的文件→`--invert-paths` 从全历史删除**；工作树问题→正常修复提交
   - **每次 `git commit` 前跑回归检查**：`scan_history.py <repo> --staged`
     （退出码非 0 = 本次提交会把敏感串写回，改掉再提交）
   - **提交信息用中性词**：写"清除身份串/内网主机别名"，绝不写具体值
4. 一次跑完重写（见 rewrite.md §4；filter-repo 会删 origin remote，记住原 URL）
5. **轮 1 不算数**——发现过什么、pattern 学到什么，全部带进轮 2

**轮 2（独立验证，强制）**
- 对重写后的仓库**从头重新执行**轮 1 第 1、2 步（pattern = 基线 + 配置 + 轮 1 全部新发现），
  必须零发现；轮 1 本来就零发现的仓库照样跑（换的是"独立复扫"的意义）
- 有任何发现 → 修复 + 重写 → 轮 3……**没有"差不多干净"**

**收尾**
1. force push 需用户确认后执行（顺序纪律见 [rewrite.md](rewrite.md#6-推送顺序纪律)）
2. 已公开过的仓库：GitHub 残留三选项见 [rewrite.md](rewrite.md#7-github-残留与三选项)
3. 更新配置：`repos.<repo> = {lastVerified: 推送的HEAD, remotes: [origin], note}`；
   **登记的同时跑 `install-hook.sh <repo>`**（登记与装 hook 永远成对，此后例行门禁归 hook）；
   向用户汇报用中性词（具体串只进配置和对话）

## 3. 提交信息规范（日常通用，不限于清洗期）

**格式（机械门禁，commit-msg 层强制）**：Conventional Commits——
`type(scope): 描述`，type 必须（feat fix docs style refactor perf test build ci chore revert），
scope 可选，描述 ≤72 字符；merge/revert/fixup 自动豁免。

**可读性（agent 规范，写 message 时遵守）**：
- **禁止一大段话**：需要展开的内容用 body 分点（`-` 开头）叙述，一点一事
- 正文与 subject 之间空一行；双语仓（~/.pi）沿用英文在前中文在后
- **不写绝对路径**（`/home/<user>/...` 是高危 pattern，落库即拦）——用相对路径或中性描述
- **不写敏感值**：token、内网主机、身份串、cookie 一律不进 message；确需说明用中性词
- （清洗期的复述禁令是本规范的最严形式，见硬约束）

## 4. 硬约束（清洗域）

- 历史重写 + force push 前必须经用户确认；重写是破坏性操作
- 二进制文件不扫内容（跳过并报告存在）；但 ignored-in-history 检查对二进制同样适用
- **白名单/allowRegex 写入是放行决定，须用户拍板（两段式）**：hook 拦下后，
  agent 先给出判断与理由（命中是什么、在哪个上下文、按「新事实」判据属真敏感还是误报、
  建议处置）；**未经用户确认，agent 不得自行写入仓内白名单或 allowRegex**——
  用户是身份串的最终权威（只有用户知道某串在某语境是否指向自己）。
  授权层级与历史重写/force push 同级：都是持久的放行/破坏性决定
- **公开上游 fork 的自动基线（仅确认时）**：推送远端经 GitHub API 确认 `fork=true`、父仓为 public 且我们无 push/admin/maintain 权限时，本次扫描自动放行精确值已存在于该父仓历史/树中的命中（含邮箱、路径等上游原有内容）；不写全局白名单。
- 扫描器误报 → 经用户确认后加配置 `allowRegex` 放行，**绝不删 baseline pattern**；
  RFC 2606/6761 保留域名邮箱（example.com/org/net、.example/.invalid/.test/.localhost，含子域）
  由扫描器内建忽略，不是白名单条目
- `scan_history.py` 的退出码即结论：非 0 就没资格 push，不看汇报措辞
- **复述禁令（防自投毒）**：清洗过程中的提交信息、汇报文件、CHANGELOG、AGENTS.md 等
  仓库内文件一律不得出现待清除串；具体值只允许存在于对话汇报和 privacy-scan.json（私有）；
  重写之后的新提交同样适用，`--push`/`--since` 增量兜底捕获
- 私有远端同样要查（默认全查；用户明确说跳过某远端时照办并在汇报中注明）
