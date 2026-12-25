# remote-run 设计定稿

来源：2025-11 会话复盘。事故链：fleet skill 未触发 → agent 直读 `~/.ssh/config`（隐私入上下文）→ 裸 ssh 撞已建立的转发端口。结论：把 skill 的操作纪律从提示层下沉到机制层。

## 原则

1. **argv 透传**：不发明参数模型，收 ssh 本身的 argv。ssh 有什么功能它就有什么——残缺的包装会被绕过。
2. **薄实现**：零解析、零改写命令内容（转发检测是拒绝的依据，不是改写的依据）。只做三件事：校验别名、注入固定 flag、落审计。
3. **信息最小化**：agent 只见别名，ssh Host 名、IP、用户、密钥永远不进上下文。连接细节的唯一事实源是 ssh config，agent 侧零读取。实践上 alias 与 Host 同名（如 host-a），透传零转换。
4. **决定权在人**：无弹窗，决策点降级为**拒绝 + 指引**（fail-closed，宁拒不猜）。
5. **CLI 而非 pi 扩展**：走 bash 面则 gate 全程在岗（simple-permission 的 C3/reviewer 看得见每次调用），D5 盲区不存在；跨 agent（Codex/Claude Code）同用一条命令；remote-ops 目录自包含（SKILL.md 判断层 + hosts.json 清单 + bin/ 机制层）。

## 形态

单文件 Python stdlib（`bin/remote-run`，Linux symlink 至 `~/.local/bin`；Windows 用 `bin/remote-run.cmd` 或 `python` 包装脚本）。stdlib 的决定性优势：审计行 JSON 序列化（argv 是任意字符深渊，`json.dumps` 稳）；零第三方依赖不碰 pip；unittest 零依赖可测。测试缝：`REMOTE_SSH_BIN`/`REMOTE_RSYNC_BIN` 环境变量替换真实命令，测试零网络。

子命令（CLI 子命令不占"工具面"注意力；语法统一为 `subcommand [--allow-once] <host> …`，逃生门只在 host 前的 wrapper 区被消化，remote argv 里的同名 token 原样透传）：

| 子命令 | 形式 | 行为 |
| --- | --- | --- |
| `exec [--allow-once] <host> [ssh-opts…] -- <argv…>` | ssh 透传 | 选项区（host 与 -- 之间）原样进入 ssh 选项区（-t/-p 可用）；无 -L/-R/-D 则注入 `-o ClearAllForwardings=yes`；有则拒绝+指引（指引命令含 host）；远端 argv 由远端 shell 按空格重组后重解析，本地引号不透传 |
| `ps [--allow-once] <host> -- <scriptblock>` | PSRP-over-SSH | 本地 pwsh Invoke-Command；无 ssh 选项区/转发面；末参为 `-` 时从 stdin 读 scriptblock；详见下方 ps 车道段 |
| `write [--allow-once] <host> <path>` | stdin 内容 | 远端先 `cp file file.bak`（不存在则跳过）再管道写入；**仅 POSIX 远端 shell**——hosts.json 可选 `shell` 字段标记非 POSIX 主机（如 powershell），命中则 fail-closed 拒绝 |
| `push [--allow-once] <host> <local> <remote>` | rsync 上行 | `-e "ssh -o ClearAllForwardings=yes"` 注入 |
| `pull [--allow-once] <host> <remote> <local>` | rsync 下行 | 同上 |
| `list [--json]` | 只读清单 | 文本四列 alias/ssh/shell/role（缺省 `-`）；`--json` 输出完整 hosts 条目数组；不落审计 |

校验规则：别名匹配 hosts.json 的 `alias` **或** `ssh` 字段任一即为在册，但 `ssh` 为 null 的是本机条目（如 local），不入在册——与 note 的 MANDATE 豁免对称（T5-tc3 F6）；不在册退出码 3；选项区转发退出码 4；write 远端备份失败退出码 9；remote argv 区的 `-L`（如 `git log -L`）是远程命令参数，不构成 ssh 转发；远端退出码透传（2/3/4/9 与之重叠，以审计行 cmd/argv 区分；powershell 主机子进程 rc≠0 被压成 1，见 powershell-hosts.md 退出码压缩律）。**拒绝也落审计**（note: refused:unregistered / refused:forwarding / refused:nonposix-shell）——探测转发这类事件最需要痕迹。FWD 检测宁宽勿漏：已知误报面为选项区以大写 L/R/D 结尾的自造参数值；漏检由注入的 ClearAllForwardings 兑底（按 ssh_config(5) 覆盖命令行与配置转发）。

**为何转发拒绝而非放行/剥离**：注入 ClearAllForwardings 会废掉转发目的；删参数是静默改写；直接放行则撞端口回归。三个自动方案各有明确伤害，拒绝+指引最诚实。

## 审计

每次 exec/write/ps/push/pull 调用（含政策性拒绝）写一行 JSONL（`~/.pi/agent/remote-run.jsonl`；Windows：`%USERPROFILE%\.pi\agent\remote-run.jsonl`）：时间、子命令、别名、argv（与 CLI 同序）、退出码、耗时、note（allow-once）；list 与 note 子命令、用法错误不落审计；进程被外部 kill（timeout/Ctrl-C）时该行缺失——超时型探测天然不留痕。纯凭据，不做定期扫描；与 pi-simple-permission 审计并存，需要时查。

ps 车道（2026-11-27）：本地 pwsh `-NoProfile -Command "Invoke-Command -HostName <host> -ScriptBlock { <text> }"`。传输仍走 ssh（复用密钥），但协议层为 PSRP——对象/编码/退出码在协议层序列化，不经 sshd→PS5.1 翻译层。无 ssh 选项区（pwsh 自管 ssh 通道，无转发面可守）。前置：控制侧 pwsh；目标侧 sshd_config 顶层 `Subsystem powershell <pwsh> -sshs`（不能落 Match 块内）。审计 cmd=ps，argv=[scriptblock 全长 verbatim]（stdin 形态同样记录全文）。退出码语义：scriptblock 内 exit N 与 exit $LASTEXITCODE 均透不出（实测 rc=0）——真 rc 经输出对象带回（`& script; Write-Output "EXITCODE=$LASTEXITCODE"`）或用 exec 车道尾缀形态；rc=1 唯一驱动是错误流（cmdlet 失败/throw/Write-Error）；开括号不配对 = 静默 rc=1 无诊断。

## 与 pi-simple-permission 的分界（通用协议，零耦合）

simple-permission 不含任何 remote-run 知识。它只提供**通用注入点** `PI_SP_ENV_NOTES`：
环境变量里的 `MANDATE` 行随每次 reviewer 调用进入 user prompt，系统级判例只说
"命中 MANDATE 则 deny 并指向 wrapper"。判例内容的**所有权在 remote-run 侧**：

```text
export PI_SP_ENV_NOTES="$(remote-run note)"   # 放 shell rc 或 pi 启动环境
```

`remote-run note` 从 hosts.json 生成 MANDATE 行（在册主机清单 + 豁免形态）。
remote-run 卸载/别人不用 remote-run，simple-permission 照常工作；其他 wrapper（如未来的
收口工具）可发布自己的 MANDATE 行，同一机制复用。

| 层 | 归属 | 内容 |
| --- | --- | --- |
| bash 里的裸 ssh/scp/rsync | pi-simple-permission（L2 reviewer + MANDATE 机制） | 通用注入点，零 remote-run 知识 |
| 判例内容 | remote-run（bin/remote-run note） | MANDATE 行：主机清单 + 豁免 |
| remote-run 命令内部 | 本仓 bin/ | 在册校验、转发拒绝、备份、审计 |

remote-run 走 bash 面，gate 全程在岗——脚本若有 bug，simple-permission 仍是第二层。这与"扩展工具面不受管辖"的旧方案相反。

### reviewer 判例（通用机制在 pi-simple-permission，内容在 remote-run）

三关语义不变，但知识来源重新分层：

1. **形态**（git@…、密钥管理、localhost、ssh -O、不可识别目标不适用）→ 写在 remote-run note 的 Exempt 行，随 MANDATE 一起注入
2. **目标**（在册别名）→ note 生成时从 hosts.json 展开主机清单，reviewer 无需知道 hosts.json 的存在
3. **可用性**（未装不设卡）→ PI_SP_ENV_NOTES 未设时无 MANDATE 行，判例自然不触发

负样本（remote-run 侧测试清单，`tests/test_remote_run.py` 的 TestNote）：

```text
git clone <仓库的 ssh 地址>   # Exempt 行覆盖，不拦
ssh host-a 'uptime'                          # MANDATE 命中 → remote-run exec host-a -- uptime
rsync -av src/ host-b:~/staging/             # MANDATE 命中 → remote-run push host-b src/ '~/staging/'
null-ssh 条目（local）                     # 不入 MANDATE 清单
```

### 关联改进（pi-simple-permission 侧）

ask 弹窗 y/s/n 均增加**可选**理由输入：y→审计、s→记忆+审计、n→回传 agent 作指引（治"想拒绝又不想折腾"）。可选是硬约束，强制输入制造新的审批疲劳。

## 残余风险

- 脚本内部嵌的 ssh（`make deploy`）：argv 面不可见，判例管不着——与 C4 让位 git-guard 同哲学，接受。
- reviewer 是 LLM，漏检率非零；漏检后果 = 回到现状（裸 bash ssh），非新增风险。
- agent 可能不知道该走 remote-run：靠 SKILL.md 指引 + 判例 deny 理由引导，工具发现弱于原生扩展工具列表——已知代价，接受。

## 落地清单

1. ✅ bin/remote-run（exec/write/ps/push/pull/list/note）+ tests（全绿，含两轮 review 回归）+ symlink + 真机冒烟
2. ✅ SKILL.md 瘦身：操作纪律节收口为 remote-run 用法 + 分工
3. ✅ pi-simple-permission：通用 MANDATE 注入（PI_SP_ENV_NOTES）+ 弹窗 y/s/n 可选理由（tests/test-mandate.mjs 17 例全绿）
4. ✅ 双 reviewer 两轮并行 review：R1 4×P1+3×P2、R2 3×P1+6×P2 全修；sp 侧两轮 2×P2+采纳 2×P3 加固
5. ⬜ 用户侧：shell rc 或 pi 启动环境 `export PI_SP_ENV_NOTES="$(remote-run note)"`（涉及个人配置，由用户自定）
6. ✅ host-b（PowerShell 远端）hosts.json 已标 `"shell": "powershell"`，write 守卫已激活（fail-closed 拒绝，提示走 exec）
