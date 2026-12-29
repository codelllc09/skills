---
name: git-guard
description: 每个对话首次对某仓库执行 Git 操作（含 status、diff、log）时检查一次门禁。仓库迁移、恢复、core.hooksPath 更改或 Git Guard 升级后复查。日常操作不重复检查。另用于处理 push 拦截、历史清洗、防灾加固和 pi-* npm 发版。
license: MIT
metadata:
  short-description: 仓库守护三域：隐私门禁·防灾加固·npm 发版
---

# git-guard：仓库守护

## 接手检查

- **首次操作**：每个对话、每个仓库只查一次，已登记也查。首次 Git 操作前在仓库根运行 `bash <skill>/scripts/install-hook.sh --ensure .`。定位仓库和检查本身不递归触发。只读任务改用 `--verify`。新建或克隆时在成功后查一次，已有模板不重装。
- **复用结果**：在对话中记住工作区根和结果，含未解决项。切目录、换分支、提交、推送和发版均不重复检查。不同工作区分开记。新对话重新计次，不写缓存。纯读文件不触发。
- **重新检查**：仓库迁移、恢复或有效 `core.hooksPath` 改变后，在目标仓库查一次，替换旧结果。恢复单个文件不算。Git Guard 升级见下文。
- **正常静默**。修复或异常只说明一次。异常不妨碍查看代码，门禁未就绪不得依赖它推送。接手不扫历史、不登记仓库、不改 Git 配置。首推、拦截和用户明确要求的检查另按对应流程处理。

## 升级

本仓 `install.sh` 在已安装的 Git Guard 内容变更后自动巡检一次。通过其他方式升级后，运行一次 `python3 <skill>/scripts/upgrade.py --registered`（Windows 可用 `py`）。只按台账路径逐仓检查，报告异常索引。已检查的当前仓库沿用本次结果。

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

- `--verify` 只读，`--ensure` 另可补齐默认私有目录缺失的 pre-push、刷新独立的标准门禁。自定义路径或混合脚本只报告。每仓一行 JSON（`index` 从 0 起，`ok`、`reason`），全部通过退出 0，有失败 1，用法错误 2。
- 缺失时用 `bash <skill>/scripts/install-hook.sh <repo>...` 部署，`--remove` 移除。安装、重跑和 `--refresh` 均核验执行位、脚本语法、前置门禁块、运行副本和组件。失败时可能已写入 hook，修复原因再验。通过只表示部署检查通过，仓库与远端登记、实际扫描另验。
- 运行副本按 `GIT_GUARD_HOME`、用户级 Agent Skills 目录、旧版 pi 目录定位。`runtime_missing`、`runtime_mismatch` 或 `scanner_mismatch` 时核对位置与版本，`selftest_failed` 时跑组件自检。
- 仅自动修改普通 sh/bash 钩子。标记残缺、重复或错序时停止，保留原文件。`delegate_unverified` 表示仓内委托与随附版本不同，须单独审查，不自动覆盖。
- 语义：增量扫描从 ref 对取范围；新 ref / 远端旧 SHA 不在本地 → 全量；删除 ref（(delete) 行）跳过；
  镜像/备份目标（`*mirror.git*`、`*/backups/*`）放行；
  加固仓自带 `tools/privacy-gate.sh` 时自动委托（全量 + 仓内哈希白名单）；
  RFC 2606/6761 保留域名邮箱（example.com/org/net、.example/.invalid/.test/.localhost，含子域）
  为内建忽略，不算发现、无需写入 allowRegex
- 可选 commit 期双层（安装与核验均加 `--staged`）：
  ① pre-commit 扫暂存区；② commit-msg 审查提交信息（绝对路径/身份串/token 落库即拦，
  改一句话比事后 amend 便宜两个数量级）；注意 **git add 即写 blob 入对象库**——
  commit 拦得住历史，拦不住悬空对象，push 层的 dangling 维度是最终兑底
  （add 错内容后 `git reset` + 清理对象才彻底）
- 韧性（fail-closed）：扫描器缺失/台账损坏/扫描超时（默认 300s，`GATE_TIMEOUT` 可调）一律拦截；
  增量范围无效（远端旧 SHA 不在本地对象库）自动退全量扫描；
  `lastVerified` 回写失败不拦 push（扫描已过）；每次运行追加审计日志
  `~/.pi/agent/privacy-gate.log`（>512KB 自动轮转 .old）
- 组件自检：`pre-push-privacy --selftest`（git/python/timeout/扫描器/台账逐项绿灯；Windows 用 `python`/`py`，脚本自动探测，另需 `realpath`/`cygpath`）
- worktree：linked worktree 与主仓共享登记台账。钩子默认共享，单独配置绝对 `core.hooksPath` 时按目标工作区解析。linked worktree 使用相对配置时拒绝安装和刷新；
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
