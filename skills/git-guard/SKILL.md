---
name: git-guard
description: git 仓库守护三域：①push 隐私门禁（pre-push hook 自动执行）与历史清洗（全量两轮、filter-repo 重写）；②仓库防灾加固（六层防线、镜像快照、破坏性命令守卫、演练）；③pi-* npm 包发版（OIDC、tag、失败诊断）。新仓（init/clone/接管）部署门禁钩、push 被门禁拦、清洗历史、加固/防误删/事故复盘、或发版时使用；日常 commit/push 不需加载（hook 自动执行），纯浏览代码、纯拉取更新不适用。
license: MIT
metadata:
  short-description: 仓库守护三域：隐私门禁·防灾加固·npm 发版
---

# git-guard：仓库守护

三域一仓：**内容不泄漏**（privacy）、**仓库不丢**（hardening）、**发布不翻车**（publish）。
例行 push 门禁已 hook 化——日常 push 零 skill，本 skill 只在被拦或低频任务时进场。

## 路由

| 场景 | 读 |
|---|---|
| push 被 hook 拦（有发现 / 未登记仓 / 未登记远端）、全量登记 | [full-scan.md](references/full-scan.md) |
| 清洗历史（filter-repo + force push，含判断表与硬保险） | [rewrite.md](references/rewrite.md) |
| 新仓加固 / 防误删 / 删除前清点 / 事故复盘 | [hardening.md](references/hardening.md)，细节 [layers.md](references/layers.md) · [incidents.md](references/incidents.md) · [checklist.md](references/checklist.md) |
| pi-* npm 发版 / 发布失败诊断 | [npm-publish.md](references/npm-publish.md) · [troubleshooting.md](references/troubleshooting.md) |

## 例行门禁速查（hook，机械形态）

日常 push **零操作**：干净 → 静默放行并自动回写 `~/.pi/agent/privacy-scan.json` 的
`repos.*.lastVerified`；有敏感发现 → 拦截并打印 findings；未登记仓/远端 → 拦截转全量。

- 部署：`bash <skill>/scripts/install-hook.sh <repo>...`（幂等，`--remove` 移除；
  兼容 `.git/hooks` 与 `core.hooksPath`，注入块置于原有内容之前防短路；
  装后自检：注入语法验证 + 组件通电检查；块内路径用 `$HOME` 展开，入库 hooks 目录不落用户名）；
  **`git init` 新仓已由全局模板自动带三件套**（`init.templateDir=~/.git-template`，
  未登记首推被拦逼出登记闭环）；`clone` 的仓仍需手动/agent 顺手装
- 语义：增量扫描从 ref 对取范围；新 ref / 远端旧 SHA 不在本地 → 全量；删除 ref（(delete) 行）跳过；
  镜像/备份目标（`*mirror.git*`、`*/backups/*`）放行；
  加固仓自带 `tools/privacy-gate.sh` 时自动委托（全量 + 仓内哈希白名单）；
  RFC 2606/6761 保留域名邮箱（example.com/org/net、.example/.invalid/.test/.localhost，含子域）
  为内建忽略，不算发现、无需写入 allowRegex
- 可选 commit 期双层（`install-hook.sh --staged`，一次装齐）：
  ① pre-commit 扫暂存区；② commit-msg 审查提交信息（绝对路径/身份串/token 落库即拦，
  改一句话比事后 amend 便宜两个数量级）；注意 **git add 即写 blob 入对象库**——
  commit 拦得住历史，拦不住悬空对象，push 层的 dangling 维度是最终兑底
  （add 错内容后 `git reset` + 清理对象才彻底）
- 韧性（fail-closed）：扫描器缺失/台账损坏/扫描超时（默认 300s，`GATE_TIMEOUT` 可调）一律拦截；
  增量范围无效（远端旧 SHA 不在本地对象库）自动退全量扫描；
  `lastVerified` 回写失败不拦 push（扫描已过）；每次运行追加审计日志
  `~/.pi/agent/privacy-gate.log`（>512KB 自动轮转 .old）
- 组件自检：`pre-push-privacy --selftest`（git/python/timeout/扫描器/台账逐项绿灯；Windows 用 `python`/`py`，脚本自动探测，另需 `realpath`/`cygpath`）
- 新仓（含新 clone）装一次；首推被拦是预期行为，走全量登记时同步装 hook（登记与装 hook 成对）
- worktree：linked worktree 与主仓共享登记台账（按主仓/公共 gitdir 匹配，无需单独登记）；
  hooks 仅当 hooksPath 为 `.git/hooks` 或绝对路径时共享（相对 hooksPath 按各 worktree 根解析，
  `install-hook.sh` 遇此组合拒绝）；`install-hook.sh` 传 worktree 路径会解析到主仓；
  mirror/pre-delete-check 按主仓归一；历史重写前必须移除其它 linked worktree（`safe-rewrite.sh` 会拒绝）
- `git push --no-verify` 可绕过——绕过即回到自律，事后补一次增量扫描

## 硬约束（跨域）

- **复述禁令（防自投毒）**：清洗/发版过程中的提交信息、汇报文件、CHANGELOG、AGENTS.md 等
  仓库内文件一律不得出现待清除串；具体值只允许存在于对话汇报和 privacy-scan.json（私有）
- 破坏性 git 操作（filter-repo / reset --hard / branch -D / gc --prune=now）先过守卫与硬保险
  （[rewrite.md §1](references/rewrite.md)、[hardening.md 铁律](references/hardening.md)）
- 历史重写与 force push 前必须经用户确认；扫描器退出码即结论，不看汇报措辞
- 不动 npm 账号设置、不建 token、不 unpublish（详见 [npm-publish.md §3](references/npm-publish.md)）
- 误报放行走配置 `allowRegex`（经用户确认后），**绝不删 baseline pattern**；私有远端默认同样要查；
  **白名单/allowRegex 写入须用户拍板**：agent 先给判断与理由，不得自行放行（详见 full-scan.md 硬约束）
- 已确认是**他人维护的公开 GitHub 仓库的 fork** 时，扫描器按次放行精确匹配且已存在于公网父仓历史/树中的串（邮箱、路径等）；不写全局 allowRegex，确认失败、父仓私有或我们能维护父仓时不启用。
