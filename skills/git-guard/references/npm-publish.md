# pi-* npm 发版流程

发布永远走 GitHub Actions OIDC（打 tag 触发），**永远不用 npm token**
（账号 token 已全灭，见 [troubleshooting.md](troubleshooting.md)）。
仅适用于配置清单内的仓库；例行 push 与隐私门禁见 SKILL.md 速查（发版的 push 同样被 hook 把关）。

## 0. 读配置

仓库清单、分支名、CI 环境需求在 `~/.pi/agent/push-publish.json`。以配置为准
（配置优先于本文件例子）。改仓库位置/加新包 → 改配置，不改 skill。

## 1. 发版（每个包相同）

1. **确认目标版本**：用户指定则用之；否则按变更内容判 semver
   （破坏性=major / 新功能=minor / 修复与杂项=patch），默认 patch。
   **先查 registry 确认该版本号未被占用**：`curl -s https://registry.npmjs.org/<pkg>` 看 `versions`
2. **预检**：`git status` 干净；确认目标仓已装隐私门禁 hook（未装先跑 `install-hook.sh`）；
   **新仓库或首次发版**：先走 [full-scan.md](full-scan.md) 全量流程
3. **升版本**：改 `package.json` 的 version；**有 `package-lock.json` 的必须同步**：
   `npm install --package-lock-only --silent`（不同步 = CI 的 `npm ci` 直接红，真实翻过车）
4. **提交 + 打 tag**：commit message 用 `chore(release): vX.Y.Z`，tag 名 `vX.Y.Z`
5. **推送**：`git push origin <branch>` + `git push origin vX.Y.Z`
   （分支名看配置：pi-hear 是 `master`，其余是 `main`——别想当然）
6. **监控**：轮询 Actions 里 tag 对应的 "Publish to npm" run 直到 completed
   （`gh api repos/<org>/<repo>/actions/runs?per_page=3`，30s 间隔；
   tag 触发的 run 用的 workflow 是 tag 所指 commit 里的那份）
7. **验证**：registry `dist-tags.latest` 指向新版本；传播延迟"几分钟"属正常，unpkg 镜像慢一步也正常。
   maintainers 邮箱应为 npm 中继别名（见 privacy-scan.json 的 allowedEmails）

## 2. 失败循环

run 失败 → `gh run view <run-id> -R <org>/<repo> --log-failed` 定位 → 修复提交 → 重新打 tag：

- **版本还没上过 npm**（publish 步骤没成功过）→ `git tag -f vX.Y.Z` + `git push -f origin vX.Y.Z`，安全
- **版本已上过 npm** → 同版本号永久作废（EPUBLISHCONFLICT），必须再升一个 patch 重新走流程；
  **绝不重推已发布的 tag**

常见故障（EOTP、404-on-PUT、prepublishOnly 测试挂、trusted publisher 过期等）的判读表在
[troubleshooting.md](troubleshooting.md)，遇到发布失败先读它。

## 3. 硬约束（发版域）

- **不动 npm 账号设置、不建 token**：账号级操作（邮箱/2FA/token）是用户的，一律请用户自己做
- **不 unpublish 历史版本**：除非用户明确拍板（会弄坏所有安装方，包括本机 pi 环境；镜像站数据照样留）
- **改 tag 前必须先确认该版本是否已上 npm**（§2 的分支判断）
- 修复提交若改了 `.github/workflows/publish.yml`，新 tag 必须指向含修复的 commit 才生效
  （run 读的是 tag 所指 commit 的 workflow）
- **force-push 纪律**：共享分支禁 force push，除非用户明确确认；重写后的 force push 见
  [rewrite.md](rewrite.md#6-推送顺序纪律)；**已发布版本对应的 tag 不重推**，tag 移动仅限该版本从未上过 npm
- 提交信息与仓库文件遵守复述禁令（full-scan.md §3，不写敏感串）
