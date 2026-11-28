# 六层详解

每层给：它挡什么、最小实现、**自检**（没有自检的一层等于没有）、边界。

---

## 0. 先做一次资产盘点

在加固之前先回答：**哪些东西丢了就真没了？**

```sh
git ls-files | wc -l                     # 入版本库的
du -sh . --exclude=.git                  # 工作区总量
git check-ignore -v <疑似路径>            # 是否在忽略区
```

把工作区划成三类，后续所有决策都据此：

| 类别 | 判据 | 处置 |
|---|---|---|
| **入版本库** | `git ls-files` 有 | git 就是历史，无需额外日志 |
| **可再生** | 有生成器 + 输入可复原（含校验单） | 备份可跳过；但要有 `PROVENANCE` 记录输入指纹 |
| **不可再生** | 一次性采集、人工裁定、上游已下架 | **必须进快照 + 异地** |

典型误判：把「大目录」整体排除在备份外，里面却混着不可再生件。

---

## 1. 日志

**挡什么**：事后无法回答「谁在什么时候改了什么」。

**最小实现**：一个唯一写入口，一次调用**双写**——

- 人读：`log/LEDGER.tsv`，`ISO时间 \t 路径 \t 动作 \t 说明`（append-only）
- 机读：`log/events.jsonl`，`{ts, actor, action, path, detail, tracked}`

路由规则：**目标在 gitignore 区 → 双写；已入版本库 → 只写 JSONL**（git 本身即历史，不稀释人读台账）。

两个必需变体：

- `note_if_changed(...)`：写盘前后取摘要，仅在字节真变动时留痕，防日志洪水
- shell / 手工补记：`python3 ledger.py <路径> <动作> <说明>`

**自检**：四栏完整／时间非降／TSV 与 JSONL 行数对账。全自动，无需人看。

**边界**：台账**必须入版本库**（见 incidents #11）。含个人痕迹的调试日志除外。

---

## 2. 机械门禁

**挡什么**：带病提交、带病推送、带病上线。

**最小实现**：一个 `check.py`，跑全部电池，任一 FAIL 非零退出。典型的电池清单：

| 电池 | 查什么 | 代价 |
|---|---|---|
| 白名单 | 已跟蹤文件不得被忽略；`.gitignore` 每条 `!` 行必须生效 | 快 |
| 日期 | 跟蹤文件出现晚于今日的日期（文档写未来的高发错误） | 快 |
| 校验单 | `sha256sum -c`；**判据是「数据件在场数」不是「目录非空」** | 中 |
| HEAD 烟测 | 在 `git worktree` 里检出 HEAD 跑关键校验——抓「克隆即坏」级错误 | 中 |
| 双检 | 项目自有的回归基线 | 中 |
| 留痕静态 | 凡写盘脚本，要么接日志库，要么在豁免表里**声明理由**（未声明即败） | 快 |
| 溯源 | 生成物的输入指纹是否与现状一致（输入整体缺席 → SKIP） | 中 |
| 台账卫生 | 格式／时序／双档对账 | 快 |
| 镜像覆盖 | 镜像是否含当前 HEAD | 快 |
| 对象库 | `git fsck --connectivity-only` | 0.01s |
| 钩子有效性 | `hooksPath` 已设时，钩子存在**且可执行** | 快 |
| 暂存区体量 | 任何暂存文件 >5MB 即败（误 `git add -A` 的兜底） | 快 |
| 家目录路径 | 跟蹤文件不得含 `/home/<user>`、`/Users/<user>`、`C:\Users\<user>`（查当前树，不吃历史白名单） | 快 |
| 确定性（可选） | 双 `PYTHONHASHSEED` 重跑生成器，产出须逐字节一致 | 慢 |

**挂载**：

- `pre-commit`：台賬快检 + 全电池。可被 `--no-verify` 绕过。
- `pre-push`：再跑一次电池。推送是最后一关，也是唯一别人看得到的一关。
- 钩子**放版本库**（`tools/hooks/`），用 `git config core.hooksPath tools/hooks` 指过去。
  `.git/hooks` 不入库，克隆即失。
- 钩子开头清 `GIT_*` 局部变量（incidents #6）。

**自检**：故意造一次违规（改一个受管文件不重跑生成器），确认提交被拒。

**隐私门禁要接进钩子，不能靠记性**：内容扫描（密钥、身份串、真实路径）往往由另一个
skill／工具负责，如果只写在文档里「每次 push 前跑一下」，实际结果就是**很少跑**
（实测：某仓库连续 45 个提交未经扫描）。接法已统一（2026-11）：

- **默认**：本 skill 的 `scripts/install-hook.sh`——增量+全局台账，
  注入到本仓 pre-push 头部（与电池检查串行，门禁在前）
- **加固仓特化**：仓内 `tools/privacy-gate.sh`（全量 + 仓内白名单），
  统一 hook 检测到即自动委托，无需另接

`privacy-gate.sh` 的结构：调用扫描器 → 用**仓内白名单**过滤已复核的命中 → 剩余即失败。
白名单三条铁律：
1. **只存 `kind + 路径子串 + match 的 sha256 前 12 位 + 理由`**，永不存明文（incidents #17）
2. **白名单入版本库**——加一条 = 一次能在 diff 里看到的决定
3. **死规则要清**——历史改写后旧规则会遮蔽新泄漏（incidents #18）

**边界**：门禁只查机械事实；语义判断（该不该改）留给人。别把门禁写成品味裁判。
历史改写本身是高危操作，另见 [rewrite.md](rewrite.md)。

---

## 3. 本地裸镜像

**挡什么**：命令毁库——`filter-repo`／`reset --hard`／`gc --prune=now`／`branch -D`。
这些能毁掉工作区仓库的全部对象，但**碰不到另一个目录里的裸库**。

**最小实现**：

```sh
git init --bare ~/backups/<repo>.git
git -C ~/backups/<repo>.git symbolic-ref HEAD refs/heads/main      # 见 incidents #4
```

`post-commit` 钩子（`scripts/hooks/post-commit`）每次提交推两个 ref：

```
HEAD:refs/heads/main                      # 便民：clone 直接可用
HEAD:refs/snapshots/<时间>-<sha8>          # 恢复依据：只增不删
```

**绝不用 `push --mirror`**——它会把镜像的 ref 一起覆盖，改写清零后镜像同步跟着清零。

**自检**：镜像须含当前 HEAD。可选加「真 clone 一次并比对树摘要」——只看 ref 存在不够，
`clone` 可能因 HEAD 指向不存在的分支而得到空树。

**边界**：与工作区**同盘**。只防误操作，不防盘坏。异地位仍靠第 5 层。

---

## 4. 快照

**挡什么**：误删、需要回滚点、单次误操作的兜底。

**最小实现**：一个 tar.gz，内含

```
repo.bundle            git bundle --all（全史，含所有分支）
ignored/               不可再生集（逐件原样）
MANIFEST.json          created_at / HEAD / 逐件 sha256 / 门禁结果摘要
RESTORE.md             还原步骤（纯 git + 系统命令）
```

**要点**：

- 默认**不含**可重建的大目录（语料、缓存），用 `--full` 另选
- 打完**立刻自校验**（解包 → 比 sha256 → `git bundle verify`）
- 滚动保留 N 代；写盘前查目标盘余量
- **快照自己不写台账**（incidents #10）
- 快照只含**已提交**状态（incidents #9）

**自检**：`verify` 子命令；更强的做法是 `drill`——还原到临时目录并重跑门禁。

**边界**：单点。同盘的快照挡不住盘坏。

---

## 5. 异地副本

**挡什么**：盘坏、整机丢、火灾。

**最小实现**：一条命令完成「造快照 → 传输 → **远端哈希校验**」。
远端哈希要兼容 Unix `sha256sum` 与 Windows `Get-FileHash`。

**自检**：每次投递都比哈希；偶尔在远端做一次解包测试（`tar -tzf`）——
比哈希更强的可用性证明。

**边界**：这一步本质需要人（或至少一次授权）。目标机是唯一真正的第二个物理位置。
**若目标机的 console 编码与源不同（如 Windows GBK），中文文件名会显示乱码——内容无损，以哈希为准。**

---

## 6. 远端分支保护

**挡什么**：误 force-push、误删分支。且它在云端，本地全毁时仍生效。

**最小实现**（GitHub）：

```sh
gh api -X PUT repos/<owner>/<repo>/branches/main/protection --input - <<'JSON'
{"required_status_checks":null,"enforce_admins":true,
 "required_pull_request_reviews":null,"restrictions":null,
 "allow_force_pushes":false,"allow_deletions":false}
JSON
```

`enforce_admins: true` 是核心——**连拥有者也不能绕过**，这正是目的：制造「刻意摩擦」。

**自检**：

```sh
git push origin main                        # 应变通
git push --force origin HEAD~1:main         # 应被拒：Cannot force-push to this branch
```

**边界**：真要重写历史再推，必须先去设置里临时关闭保护。关闭前先 `backup` + `drill`。
