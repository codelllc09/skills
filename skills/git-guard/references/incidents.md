# 事故原型目录

每条都是真实发生过的，附**症状 → 根因 → 守卫 → 验收**。
标 `[演练]` 的是在灾难演练中被逼出来的，不是推演。

---

## 1. 空路径清单 + `--invert-paths` = 删光整库

**症状**：`git ls-files` 归零，工作树文件全没，`git log` 空。仓库只剩 gitignore 区。

**原型**：

```sh
ALLP=$(git log --all --name-only --format= | sort -u | grep -E '...')   # ← 返回空
git filter-repo --invert-paths --paths-from-file <(echo "$ALLP" | sed 's/^/literal:/')
```

**根因**：`<(echo "" | sed ...)` 产出一行 `literal:`。空路径在 filter-repo 的语义里**匹配一切**，
配 `--invert-paths`（反选）即「移除全部」。**不是命令的错，是程序生成的输入没验非空。**

**守卫**：`safe-rewrite.sh` 在运行前校验一切路径清单参数，四类一律拒绝：
空文件（0 字节）／只有空行／含 `literal:` 空模式／条目在历史中**全部不存在**。

**验收**：
```sh
printf '' > /tmp/p.txt;  ./safe-rewrite.sh -- true --paths-from-file /tmp/p.txt   # 应拒绝
printf 'literal:\n' > /tmp/p.txt; ./safe-rewrite.sh -- true --paths-from-file /tmp/p.txt  # 应拒绝
printf 'literal: NO_SUCH\n' > /tmp/p.txt; ./safe-rewrite.sh -- true --paths-from-file /tmp/p.txt  # 应拒绝
printf 'literal: README.md\n' > /tmp/p.txt; ./safe-rewrite.sh -- true --paths-from-file /tmp/p.txt  # 应放行
```

---

## 2. 钩子文件在，但没 `chmod +x` → git 静默跳过

**症状**：某个提交之后，镜像里没有对应的快照 ref。但仓库看起来一切正常。

**根因**：git 对不可执行的钩子只打一行 hint 就跳过：
`hint: The '.../post-commit' hook was ignored because it's not set as executable.`
这行极易被淹没。

**守卫**：电池检查 `core.hooksPath` 已设时，每个钩子必须**存在且可执行**。
`hooksPath` 未设（净室克隆／CI）属正常，判 SKIP。

**验收**：`chmod -x tools/hooks/post-commit && python3 check.py` → 应变红。

---

## 3. 镜像同步的 push 触发 pre-push → 死锁 `[演练]`

**症状**：`mirror-sync` 永远失败，镜像永不更新。手动跑报的是 pre-push 的门禁错误。

**根因**：`mirror-sync` 用 `git push` 推到本地裸库 → git 仍然运行 `pre-push` 钩子 →
而 pre-push 的电池正在检查「镜像是否覆盖 HEAD」→ 同步前必然不覆盖 → 拒绝 → 死锁。

**守卫**：镜像同步显式绕过钩子（`git -c core.hooksPath=/dev/null push ...`），
且 `pre-push` 对「目的地是镜像路径」直接放行（备份动作不是对外发布）。

---

## 4. 裸库 HEAD 指向 `refs/heads/master` → clone 出空工作树 `[演练]`

**症状**：`git clone <mirror>` 成功，但目录里只有 `.git`；`git ls-files` 为 0。

**根因**：`git init --bare` 生成的 HEAD 指向 `refs/heads/master`，若只推了 `refs/heads/main`，
HEAD 就指向一个不存在的 ref。git 只警告 `remote HEAD refers to nonexistent ref`，退出码 0。

**守卫**：初始化与每次同步都把裸库 HEAD 纠正到实际分支（`git -C <mirror> symbolic-ref HEAD refs/heads/main`）。

---

## 5. `clone` 默认不拷 `refs/snapshots/*` `[演练]`

**症状**：镜像是好的，但 clone 出来的仓库里 `refs/snapshots` 空空。

**根因**：`git clone` 只拉 `refs/heads/*`。只增不删的快照 ref 是自定义命名空间，不在其列。

**守卫**：镜像同时推 `refs/heads/main`（便民，供 clone 直接可用）与 `refs/snapshots/<…>`（恢复依据）。
取旧点须显式：`git fetch origin '+refs/snapshots/*:refs/snapshots/*'`。

---

## 6. 钩子里的 git 局部环境变量带偏子进程 `[实撞]`

**症状**：`pre-commit` 里跑门禁，门禁里的 `git worktree add` 失败：
`Preparing worktree (detached HEAD ...)` 之后报错。

**根因**：钩子运行期间 git 注入 `GIT_DIR`／`GIT_INDEX_FILE` 等局部变量，指向钩子用的临时索引；
子进程里的 git 命令继承这套变量后跑偏。

**守卫**：钩子开头清掉它们：

```sh
while read -r _v; do unset "$_v" 2>/dev/null || true; done < <(git rev-parse --local-env-vars)
```

---

## 7. 「目录非空」判据在净室克隆里恒真 `[演练]`

**症状**：CI / 全新克隆上，语料校验电池恒失败（文件不存在），而非按设计 SKIP。

**根因**：判据写的是「`sources/` 目录非空」。但该目录里有 `BUILD.md`／`SHA256SUMS` 等**跟蹤文件**，
净室克隆里必然非空 → 判成「语料在」→ 去校验 → 缺件 → 失败。

**守卫**：判据改成「**校验单所列数据件**在场几个」：全无 = SKIP，部分在 = 按校验单对账。

**通用教训**：区分「目录存在」「目录有文件」「**数据**在场」三件事。

---

## 8. 溯源校验在无数据克隆里误报「输入漂移」 `[演练]`

**症状**：记录时输入 31 件，净室克隆里 3 件 → 判漂移 → FAIL。但那是正常的「语料不在」。

**守卫**：指纹里额外记「这批路径中有几件落在 gitignore 区」。
**记录时含忽略区数据件、验证时一件都不含 ⇒ 该输入整体不在场 ⇒ SKIP**，不是 FAIL。

---

## 9. 备份只含**已提交**状态

**症状**：备份完继续干活，事后回滚发现最近的改动不在快照里。

**根因**：`git bundle` 打的是 refs，未提交的工作区改动不在内。

**守卫**：备份前检查 `git status --porcelain`，非空则显著警告；演练脚本同理，
工作区脏就跳过「重跑生成物验确定性」这一类会改动工作树的步骤。

---

## 10. 快照每次都写台账 → 工作区常脏 → 稀释信号

**症状**：定时备份一开，`events.jsonl` 每天都显示 modified，`git status` 永远不干净，
「工作区洁净」这条纪律失去信号价值。

**守卫**：**快照自己不写台账**——`MANIFEST.json`（含 created_at／HEAD／逐件 sha256）就在快照里，
它自己即记录本。只让低频率、有诊断价值的事件（演练、恢复、改写）进台账。

---

## 11. 台账自己不入库

**症状**（差点发生）：台賬立意是「git 之外的第二历史」，但它躺在 gitignore 区。
**盘坏时，二重历史与 git 同归于尽。**

**守卫**：`IGNORED_CHANGES.log` ＋ `events.jsonl` ＋ 管道明细日志全部显式加白名单入版本库；
只留真正含个人痕迹的调试日志（如击键回显）在忽略区。

---

## 12. 镜像只推 HEAD → tag 一个都没进去

**症状**：本地 5 个里程碑 tag，镜像里 0 个。仓库毁了之后，「已知良好点」全丢——
只剩一串无名的快照 sha。

**根因**：`mirror-sync` 只推了 `HEAD:refs/heads/main` 与 `HEAD:refs/snapshots/...`。
`git push <remote> HEAD` 不会带上 tag、notes、stash。

**守卫**：同步时额外推 `refs/tags/*`、`refs/notes/*`。电池里加一条：
**镜像的 tag 数必须等于本地 tag 数**，缺一个就 FAIL。

**次级坑**：`refs/stash` 是 git 的 "funny ref"，远端直接拒收
（`refusing to update funny ref 'refs/stash' remotely`），而且它是**会移动**的单条 ref。
正确做法是同步时改存到 `refs/archive/stash-<时间戳>`——既绕开 funny ref 限制，
又把它变成只增不覆盖的存档。

**验收**：`git tag x && ./tools/mirror.sh sync && git -C <mirror> tag -l` → 应看到 x。

---

## 13. 恢复卡只存在于仓库里

**症状**（灾难时才发现的荒诞）：`RECOVERY.md` 写得很全，但它就躺在那个已经被毁掉的仓库里。

**守卫**：恢复卡双份——
- **入版本库**（任何 clone 都带着，包括从镜像 clone 的）
- **放快照旁并随异地投递**（`~/backups/<repo>/RECOVERY.md` + 远端同目录）

**验收**：删掉工作区后，从快照目录能直接读到 `RECOVERY.md`。

---

## 14. 还原从没被计时 → 不知道 RTO

**症状**：出事时才发现「我以为十分钟，实际两小时」。

**守卫**：`drill` 记录并打印总耗时，写进台账。RTO 是量出来的，不是估的。
演练本身也要跑在冷路径上（解包、clone、跑门禁），不能只看 `ls` 能列出文件。

---

## 15. `rm -rf` / `mv` 之前没人清点

**症状**：以为「都推了」，删完发现本地有 3 个未推送提交 + 2 条 stash + 一堆忽略区原始件。

**守卫**：`scripts/pre-delete-check.sh`——未推送提交／未提交改动／stash／未跟踪文件／
**忽略区里的不可再生资产（按体量排序）**／镜像覆盖／未合并分支，七项全过才返回 0。

**通用教训**：「有远端」不等于「有副本」，`git push` 只送已提交的分支引用，
stash、未跟踪、忽略区的东西一概不带。

---

## 16. `--replace-text` 缺 `==>` 的行 → 静默整行替换

**症状**：改写跑成功、无报错，但某些文件的内容被意外替换（如整段变成 `***REMOVED***`）。

**根因**：`filter-repo --replace-text` 的每一行是 `旧==>新`。**没有 `==>` 的行会被当成
「整行字面量 → 替换为默认值「***REMOVED***」」**，不报错。和空清单是同一类 bug 的另一个入口。

**守卫**：`safe-rewrite.sh` 校驗 `--replace-text`／`--replace-message` 的文件参数，
逐行检查 `==>`；并检查文件非空（空文件＝什么也不替换，等于白跑）。

**验收**：`printf 'no separator\n' > /tmp/bad.txt` → 应被拒绝。

---

## 17. 白名单/黑名单文件自己成了泄漏源

**症状**：加了隐私扫描，结果扫描器报「隐私清单里有敏感串」。

**两种实际形态**：
- CI 用**黑名单**：`BAD='<身份串>@|<另一个>@|...'` ——把禁用 token 原文写进了公开文件
- 白名单的**理由字段**写了明文：`identity  dict.yaml  <hash>  用户裁定：词典 <身份串> 为数据列`

**根因**：清单需要「指名道姓」，而指名道姓本身就是披露。黑名单尤其糟——它等于**断言**
「这些串是本作者的身份串」，把字符巧合升级成声明。

**守卫**：
- 黑名单改**白名单**（只允许合法值，不列禁止值）
- 白名单只存 `kind + 路径子串 + match 的 sha256 前 12 位 + 理由`，**永不存明文**
- 理由字段也要检查——前 12 位哈希能反查出短串吗？不能，但理由里别写原文

**验收**：`grep -c '<已知身份串>' <白名单文件>` → 必须 0。

---

## 18. 改写之后：镜像与白名单的连带故障

**症状 A**：历史改写完成，`git push --force` 却被**自己的 pre-push** 拦下——
报「镜像未覆盖 HEAD」。

**根因**：改写了 → HEAD 变了 → 镜像还是旧 HEAD → 门禁的「镜像覆盖」电池必然失败。
门禁没错，是操作顺序错了。

**处置**：`mirror.sh sync` **必须在 push 之前**。

**症状 B**：重写清掉一批历史命中，白名单里对应的条目成了**死规则**。

**根因**：白名单按「kind + 路径子串 + 哈希前缀」匹配。历史没了，规则还在。
死规则不是无害的——它会把**将来**同类新泄漏一起放行。

**处置**：重写后重建白名单（从当前扫描结果生成），把死规则逐条剔除。

---

## 19. 备份目标落在 `/tmp`（tmpfs）

**症状**：`git bundle` 报 `write error: Disk quota exceeded`，而 `df -h /home` 明明还有几百 G。

**根因**：`/tmp` 常挂成 tmpfs（内存盘），容量独立且小；有些系统还带配额。
**内存盘不是备份介质**——重启即失。

**守卫**：备份/快照目录默认写到 `$HOME` 所在的持久盘；`backup.sh create` 会检查目标盘余量，
但查不出「这是 tmpfs」——所以约定写死：**`--out` 永不指向 `/tmp`**。
