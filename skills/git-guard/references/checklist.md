# 落地清单

照顺序勾。**每项都要跑验收命令**——没验证过的一层等于没做。
`<repo>` = 目标倉庫根目錄，`<tools>` = `<repo>/tools`。

---

## 阶段 0：资产盘点（15 分钟）

- [ ] `git ls-files | wc -l` 与 `du -sh . --exclude=.git` 记下来
- [ ] 列出所有忽略区大目录，逐个人工判定：**可再生 / 不可再生**
- [ ] 把不可再生集写进 `RECOVERY.md`（后面备份只打这些）
- [ ] 反查：忽略区里有没有混着不可再生件（典型误判：整个 `data/` 被排除，里面有唯一采集）

---

## 阶段 1：日志（30 分钟）

- [ ] 写 `tools/ledger.py`：`note(path, action, detail)` 双写 TSV + JSONL
- [ ] 路由规则：目标在 gitignore 区 → 双写；已入庫 → 只写 JSONL
- [ ] `.gitignore` 显式放行台账与 JSONL（**注释必须独立成行**，行内尾注会让规则失效）
- [ ] 把现有写盘脚本逐个接上（grep `open(.*'w'`、`>>` 找候选）
- [ ] 验收：`python3 tools/ledger.py --selfcheck` → 格式/时序/双档对账全过

---

## 阶段 2：门禁（1–2 小时）

- [ ] 写 `tools/check.py`，把机械检查做成电池，任一 FAIL 非零退出
- [ ] 至少要有：白名单生效、未来日期、校验单、**钩子有效性**、**镜像覆盖**、对象库 fsck、
      **家目录路径**（跟蹤文件不得含 `/home/<user>`）、**暂存区体量**（>5MB 即败）
- [ ] 钩子放进 `tools/hooks/`（**入版本库**），`git config core.hooksPath tools/hooks`
- [ ] `chmod +x tools/hooks/*`（否则 git 静默跳过 —— incidents #2）
- [ ] 钩子开头清 `GIT_*` 局部变量（incidents #6）
- [ ] 验收：故意改一个受管文件不重跑生成器 → `git commit` 被拒
- [ ] 验收：`chmod -x tools/hooks/pre-commit` → 门禁报「钩子不可执行」
- [ ] **隐私门禁**：放 `tools/privacy-gate.sh`，接进 `pre-push`
- [ ] 白名单 `tools/privacy-allow.txt` 只存 `kind + 路径子串 + sha256 前12位 + 理由`（勿写明文）
- [ ] 验收：白名单里 `grep` 已知身份串 → 必须 0 命中
- [ ] 验收：造一个 `/home/<user>` 字符串进跟蹤文件 → 家目录电池变红

---

## 阶段 2.5：删除前清点

- [ ] 放 `tools/pre-delete-check.sh`
- [ ] 验收：造一个未推送提交 + 一条 stash → 脚本返回 1；清理后再跑返回 0
- [ ] 把「`rm -rf` 仓库前先跑它」写进 AGENTS / CONTRIBUTING

---

## 阶段 3：本地裸镜像（20 分钟）

- [ ] 放 `tools/mirror.sh`，`./tools/mirror.sh init`
- [ ] `tools/hooks/post-commit` 自动 `sync`
- [ ] 验收：`git commit --allow-empty` 后 `./tools/mirror.sh status` → 「HEAD 在镜像中」
- [ ] 验收：`./tools/mirror.sh backfill` → 全史每个提交都有 `refs/snapshots/*`
- [ ] 验收：打一个 tag → sync → `git -C <mirror> tag -l` 能看到（incidents #12）
- [ ] 验收：`git clone <mirror> /tmp/x && ls /tmp/x` → **非空**（incidents #4/#5）

---

## 阶段 3.5：历史改写（仅在确有泄漏时）

- [ ] 先按 [rewrite.md](rewrite.md) 的「0. 先判断该不该改写」四问过一遍
- [ ] 优先 `--replace-text`（纯文本替换），而非 `--paths-from-file`（删路径）
- [ ] 规则文件每行必须是 `旧==>新`（缺分隔符会静默整行替换为 `***REMOVED***`）
- [ ] `mirror sync` 必须在 `push --force` **之前**（否则自己的 pre-push 会拦下）
- [ ] 事后三重验证：逐串 `-S`、全史 `git grep`、扫描器全史
- [ ] 重建白名单（剔除死规则）、更新 `lastVerified`、打 `<日期>-clean` tag

---

## 阶段 4：快照（1 小时）

- [ ] 写 `tools/backup.sh`：`create / verify / restore / drill / offsite`
- [ ] create 内容：`repo.bundle --all` + 不可再生集 + `MANIFEST.json`（逐件 sha256）+ `RESTORE.md`
- [ ] 打完自动 `verify`；写盘前查目标盘余量
- [ ] 滚动保留 N 代
- [ ] **备份目标不得在 `/tmp`**（多数系统上是 tmpfs：容量小、断电即失）
- [ ] 验收：`./tools/backup.sh verify` → bundle 可验、逐件哈希相符
- [ ] 验收：`./tools/backup.sh drill` → 还原到临时目录并跑门禁全绿

---

## 阶段 5：异地（20 分钟）

- [ ] 写 `offsite` 子命令：造快照 → `scp` → **远端哈希比对**
- [ ] 远端兼容 Unix `sha256sum` 与 Windows `Get-FileHash`
- [ ] 验收：投递后比对哈希一致；远端 `tar -tzf` 能列出内容（比哈希更强的可用性证明）
- [ ] 把取回命令写进 `RECOVERY.md`（含「远端 console 编码不同时中文显示乱码，内容无损」）
- [ ] **RECOVERY.md 在快照旁留副本并随投递送一份**（incidents #13）

---

## 阶段 6：远端保护（5 分钟）

- [ ] `gh api -X PUT repos/<owner>/<repo>/branches/main/protection ...`（禁 force-push、禁删、enforce_admins）
- [ ] 验收：`git push origin main` 通；`git push --force origin HEAD~1:main` 被拒
- [ ] 在文档里写明：真要重写历史须先临时关闭保护，**关闭前先备份 + drill**

---

## 阶段 7：恢复与演练（30 分钟）

- [ ] 写 `RECOVERY.md` **入版本库**——任何 clone 都带着它
- [ ] 内容只用纯 git / 系统命令（事故后仓库内脚本已随工作树删光）
- [ ] 写 `tools/setup.sh`：hooksPath / reflog / mirror-init / 门禁自检（这些都在 `.git/config`，**不入库**）
- [ ] 在临时克隆里**重演事故**，再恢复，确认：
  - [ ] 事故后确实归零（证明重演有效）
  - [ ] 恢复后提交数与文件数与事故前一致
  - [ ] 恢复体门禁全绿
  - [ ] `RECOVERY.md` 在恢复体里
- [ ] 记录 **RTO**（演练总耗时）并写进台账——未测过的还原不是还原
- [ ] 把演练结果记进台账

---

## 之后：维持

- [ ] 大改之后：`./tools/backup.sh offsite --fresh`
- [ ] 每个月或每次改管道：`./tools/backup.sh drill`
- [ ] 门禁红了不要用 `--no-verify` 糊过去——那是把防线自己拆了
- [ ] 里程碑打附注 tag：`git tag -a v<日期> -m "<状态>"`

---

## 常见返工点

| 现象 | 大概率原因 |
|---|---|
| CI 上校验电池恒失败 | 判据用了「目录非空」，净室克隆里跟蹤文件让它恒真（incidents #7） |
| 溯源在全新克隆报漂移 | 没区分「输入整体缺席」与「输入被改」（incidents #8） |
| 镜像永不更新 | 同步的 push 被自己的 pre-push 拦下（incidents #3） |
| clone 镜像得空目录 | 裸库 HEAD 指向不存在的分支（incidents #4） |
| 定时备份后 `git status` 永远脏 | 快照自己写了台账（incidents #10） |
| 某个提交漏了快照 | 钩子当时不可执行（incidents #2） |
