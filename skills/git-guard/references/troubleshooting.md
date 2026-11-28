# 发布故障判读表（2026-11 实战沉淀）

## npm 2026 认证新规（背景，不可绕过）

- 账号 token 已在 2026-11-01 换邮箱时被 npm 全部撤销；此后未再建
- bypass-2FA granular token 的**直接发布权 2027-01 起**也要取消（github.blog changelog 2026-07-31）
- 唯一长期路径 = **GitHub Actions OIDC trusted publishing**（打 tag → workflow 自动发布，零 token）
- 包设置若为 "Require 2FA and disallow tokens"（严格档），任何 token 一律发布失败——这不是故障，是预期行为；OIDC 不受影响

## 症状 → 判读 → 处置

| 症状 | 判读 | 处置 |
|---|---|---|
| CI `npm publish` 报 `E404 PUT ... Not found` | npm 对鉴权失败的伪装（故意不暴露包存在性） | 别建 token；确认走的是 OIDC workflow（`id-token: write` 权限在） |
| `EOTP` / "requires one-time password" | token 类 2FA 门槛（token 无 bypass / 包在严格档） | 同上，OIDC 才是出路；不要试图找 6 位码（账号 2FA 是 passkey，无数字码） |
| `EPUBLISHCONFLICT` / "cannot publish over" | 该版本号已在 npm 上 | 同号永久作废，升一个 patch 重走流程 |
| run 成功但 registry 没有新版本 | 传播延迟（正常几分钟） | 等 2-3 分钟再查；unpkg 镜像可作旁证 |
| `npm ci` 在 CI 红 | package.json 与 lockfile 的 version 不同步 | 本地 `npm install --package-lock-only` 后重新提交打 tag |
| `ENEEDAUTH` / "Unable to authenticate" | trusted publisher 配置与 workflow 不匹配 | 核对 npmjs.com 包 Settings → Trusted Publisher：org=`codelllc09`、repo 名、workflow 文件名（含 .yml，大小写敏感）；或配置已过期（创建后 2 天内未成功首发会失效，删了重建） |
| prepublishOnly 的测试在 CI 挂 | CI 机器缺该包测试环境的依赖（本地有≠CI有） | 查配置文件里该 repo 的 `ciEnv` 字段，缺什么在 publish.yml 里补装 |
| trusted publisher 提示不允许 direct publish | 配置时没勾 "Allow npm publish"（默认只允许 stage） | 用户在 npmjs.com 改配置（勾上 Allow npm publish） |

## 各包 CI 环境需求速查（权威来源：~/.pi/agent/push-publish.json 的 ciEnv）

- 有 python 依赖的一律 `actions/setup-python` + `pip install --disable-pip-version-check <pkgs>`
- pi-look 是唯一需要 apt 包的（fonts-noto-cjk，测试合成 CJK 文字图）

## 新包接入清单（一次性）

1. 仓库加 `.github/workflows/publish.yml`（模板：`permissions: contents: read + id-token: write`、node 24、`npm ci` + `npm publish --access public`，无任何 token env）
2. package.json 的 `repository.url` 必须与 GitHub 仓库完全一致（OIDC 校验项）
3. **npm 平台限制（2026-11-03 pi-bash-session 实战确认）**：Trusted Publisher 的配置入口（网站包 Settings / `npm trust` CLI）都要求**包已存在**——不存在「pending/预登记」机制（npm/documentation#1926）。因此**全新包名的首版必须人工 bootstrap**：
   ```bash
   npx -y npm@11 login                      # WebAuthn 会话（本机 npm 10 不支持，用 npx 临时 11）
   npx -y npm@11 publish --access public    # 首版；prepublishOnly 全门禁照跑
   npx -y npm@11 trust github <pkg> --file publish.yml --repo <org>/<repo> --allow-publish -y
   ```
   顺序不能乱：未登录时 trust 报 E401；包不存在时 publish 404。bootstrap 后的下一个 tag 版本走正常 OIDC 流程验证。
4. `npm trust`/网站配置后 **2 天内**完成首次成功发布，否则配置过期重来
5. 验证 trust 生效的信号：CI 的 publish 错误从 **E404 → EPUBLISHCONFLICT/成功**（404 是 npm 对鉴权失败的伪装；若 0.2.0 已人工发布，rerun CI 报 EPUBLISHCONFLICT 恰好证明 OIDC 链路通——该失败为良性，同号版本号永久作废，下个版本自动回归正常）
6. 把包登记进 `~/.pi/agent/push-publish.json`；实装验证用已安装包直接 `pi -p`（**不要**再叠加 `-e npm:<pkg>`，双实例会报工具名冲突）

## 已裁定事项（勿再提议）

- 历史 npm 版本元数据里保留的旧邮箱（不复述，见 privacy-scan.json）：不可改、不 unpublish，用户 2026-11-01 已拍板保持现状
- SimpleLogin 别名邮箱、Chrome passkey 2FA：均为用户账号设置，模型不碰
