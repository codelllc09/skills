# 历史重写手册（git-filter-repo）——唯一权威

> 2026-11 合并：原 privacy-scrub 配方版与 repo-hardening 作业版合一。
> 工具：`git-filter-repo`（本机在 `~/.local/bin/git-filter-repo`）。
> **一次 filter-repo 调用合并所有处置**，不要分多次跑（每次重写都改写全部 sha）。

## 0. 先判断该不该改写

改写代价固定：**从受影响的第一个提交起，后续全部换 SHA**、tag 全部重建、需临时关分支保护、镜像与异地全部重对。先问：

| 问题 | 若答「是」 |
|---|---|
| 泄漏的是**密钥/token**（可直接被利用） | 必须改写，且立即轮换凭据 |
| 泄漏的是**身份断言**（文件里明说「这些是我的身份串」） | 建议改写——它把巧合变成了声明 |
| 泄漏的是**用户名/绝对路径**，且用户名已在别处以数据形式公开 | 可接受，写进白名单并注明理由 |
| 泄漏的是**误提交的大文件** | 改写，否则克隆体积永久变大 |

判据：**「读者能否从中得到一条关于作者的新事实」**。字符巧合不算。

## 1. 重写前硬保险（2026-11-05 rime 事故条款，强制，违一即停）

事故复盘：空路径清单喂给 `--paths-from-file`，空行＝匹配一切，本地全史+跟踪文件
一瞬清空且被 gc，不可逆。以下五条即为此教训固化：

1. **先 bundle 后动刀**：任何重写前先 `git bundle create ~/git-backup-$(date +%s).bundle --all`
   （成本秒级）。没有 bundle，不许执行 filter-repo。
2. **清单必须验非空验条数**：凡「生成清单→喂给破坏性工具」的管道（paths-from-file/
   replace-text/mailmap），落盘后先 `[ -s 文件 ]` 且条数与预期相符（`wc -l`），异常即中止。
   **空清单＝匹配一切＝删库**，不是 no-op。
3. **抛弃式克隆上演练**：`git clone --no-hardlinks <repo> /tmp/rewrite-dryrun`，在克隆上
   跑完整 filter-repo 命令并验证（对象数/树 diff/扫描器），无误才对真仓执行同一条命令。
4. **一次收齐，拒绝剥洋葱**：待删/待改路径先用 `git log --all --name-only --format= | sort -u`
   枚举**全部**历史形态（改名/迁移/中间布局都算），凑齐后一次过；多轮补删＝多轮全量
   重写＝多轮风险敞口。
5. **未推送的历史是脆弱的历史**：变更季结束即推送（公开仓或私有 mirror）。重写前若
   存在从未推送的提交，先 bundle（第 1 条）并提醒用户可先推私有远端再动刀。

## 2. 准备

```sh
cd <repo>
git status --porcelain          # 必须为空
git worktree list               # 必须只剩主仓
```

存在 linked worktree 时先 `git worktree remove <path>` / `git worktree prune`：`filter-repo --force`
会跳过它自己的多 worktree 检查，改写共享历史会让其它 worktree 的 index/工作树停在旧内容。
`safe-rewrite.sh` 遇多个 worktree 直接中止。

加固仓（装了 tools/ 守卫的）额外先跑 `./tools/mirror.sh sync` + `./tools/backup.sh create`
（快照写家目录所在的盘，不要写 /tmp——多数系统上是 tmpfs，容量小且断电即失）。
`safe-rewrite.sh` 会自动再做一次，但自己先做——它失败时你仍在原状态。

## 3. 处置配方

### replace-text / replace-message

每行 `旧串==>新串`（缺省 `==>***REMOVED***`），`literal:`/`regex:` 前缀可选。同一文件可同时喂给
`--replace-text`（blob 内容）和 `--replace-message`（提交信息——**信息里也有身份串**）。

- 替换值选中性词（`redacted`、`gpu-host`、`staging`），保留可读性；不要用空串（历史 diff 会显得损坏）
- **陷阱**：缺 `==>` 的行，filter-repo 当成「整行字面量 → 替换为默认值 `***REMOVED***`」——**静默且影响面很广**；
  `safe-rewrite.sh` 会拦截这类行
- **先量化影响面**，确认替换面不超出预期：
  ```sh
  git log --all --format=%h -S"<旧串>" | wc -l            # 影响几个提交
  git log --all --format='%s%n%b' | grep -E "<模式>"       # 提交信息里有没有
  ```

### mailmap（作者/提交者归一）

```
新名 <新邮箱> <旧邮箱>          # 按邮箱归一
新名 <新邮箱> 旧名 <旧邮箱>     # 按名+邮箱归一
```

本机标准身份：`codelllc09 <75512600+codelllc09@users.noreply.github.com>`。

### 从全历史删除文件（ignored-in-history 违规专用）

```bash
git filter-repo --path secrets.env --invert-paths --force   # 可与上面合并同一次调用
```

「曾提交后又被 ignore」的文件必须从历史消失，替换没有意义。

## 4. 执行

加固仓用壳（事前快照＋输入清单校验＋事后非空判定）：

```sh
./tools/safe-rewrite.sh --note "清除历史中的 X" -- \
    git filter-repo --force --replace-text /tmp/r.txt --replace-message /tmp/r.txt --mailmap /tmp/mm
```

无壳的仓库：硬保险五条人工过一遍后直接跑 filter-repo。**优先 `--replace-text` 而不是
`--paths-from-file`**——前者只改内容不动结构，天然避开「空清单匹配一切」。

filter-repo 会**移除 origin remote**（预期行为）。事后判定打印提交数/文件数，归零即判灾难并给还原命令。

## 5. 验证（两轮 + 三重，缺一不可）

**轮 2（独立复扫，强制）**：从头重跑 full-scan.md 轮 1 的扫描与盲区步骤
（pattern = 基线 + 配置 + 轮 1 全部新发现），必须零发现。轮 1 本来就零发现的仓照样跑。
没有「差不多干净」——有任何发现就修复 + 重写 + 轮 3。

**三重机械验证**：

```sh
# ① 逐串 -S：应为 0
git log --all --format=%h -S"<旧串>" | wc -l
# ② 全史逐提交 grep：应为空
git rev-list --all | while read c; do git grep -lE "<模式>" "$c" 2>/dev/null; done | sort -u
# ③ 扫描器全史：应只剩白名单命中
python3 <skill>/scripts/scan_history.py <repo>   # Windows 用 python
```

再确认 tag 数量不变（filter-repo 会重建附注 tag）。

## 6. 推送（顺序纪律）

0. 硬保险五条全过 + 轮 2 零发现，才允许走到这里；force push 需**用户确认**
1. `git remote add origin <url>`（filter-repo 删掉了）
2. 加固仓：`mirror.sh sync` **必须先于 push**——门禁查「镜像覆盖 HEAD」，HEAD 变了不同步会自己拦自己
3. 临关分支保护 → force push → 恢复保护：
   ```sh
   gh api -X DELETE repos/<owner>/<repo>/branches/main/protection
   git push --force origin <branch> && git push --force --tags origin
   gh api -X PUT repos/<owner>/<repo>/branches/main/protection --input - <<'JSON'
   {"required_status_checks":null,"enforce_admins":true,"required_pull_request_reviews":null,
    "restrictions":null,"allow_force_pushes":false,"allow_deletions":false}
   JSON
   ```
4. npm 已发布版本与 git 历史无关，重写不影响 registry；tag 指向变化属预期

## 7. GitHub 残留与三选项

旧 commit 对象在 GitHub 上**仍可按 SHA 访问**直到官方 GC（时长不确定，可无限期）：

1. **接受**：零 fork/star、暴露窗口短时通常够用
2. **提工单**：GitHub Support 请求立即 GC（私有仓自动；公开仓说明敏感理由）
3. **删库重建**：零 star/fork/issue 的新仓可选，URL 不变最彻底；代价是 Actions 配置/secrets/trusted publisher 要重建

## 8. 收尾

- **白名单重建**：重写消掉一批历史命中，对应白名单条目成**死规则**——会遮蔽同类新泄漏，逐条清理
- 台账更新（`repos.<repo>.lastVerified` = 新 HEAD）；向用户汇报用中性词
- **打标记 tag**：`git tag -a v<日期>-clean -m "历史重写：<中性描述>"`，考古时一眼区分重写前后
- **镜像与异地重对**：`mirror.sh sync`、`backup.sh offsite --fresh`
- **旧历史保留一段时间**：镜像旧快照 ref、`~/backups/pre-rewrite/*.bundle` 只在本地，确认无恙后再删——它们是「重写后发现删错了」的唯一退路
- 本地 reflog 已过期 + 自动 gc；验证以扫描器为准，不信任工具自述

## 9. 常见坑

| 现象 | 原因 |
|---|---|
| `write error: Disk quota exceeded` | 备份目标在 /tmp（tmpfs），改到家目录所在的盘 |
| 自己的 pre-push 拦下强推 | 镜像还没新 HEAD → 先 `mirror.sh sync` |
| tag 推不上去 | 同上，镜像缺新 tag |
| 重写后仓库体积反而变大 | 被改写 blob 失去跨版本 delta 压缩，无害，`gc` 可缓解 |
| 白名单条目全在但门禁仍报警 | 新命中的 sha256 前缀不同 → 真泄漏，不是误报 |
| 提交信息里仍有敏感串 | `--replace-text` 只改文件内容，消息要 `--replace-message` |
| 清洗提交本身写进了敏感串 | 违反复述禁令；重写后的新提交靠 `--staged` 回归检查兜底 |
