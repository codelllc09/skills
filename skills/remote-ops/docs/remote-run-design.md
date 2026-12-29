# remote-run 设计定稿

来源：2025-11 会话复盘。事故链：fleet skill 未触发 → agent 直读 `~/.ssh/config`（隐私入上下文）→ 裸 ssh 撞已建立的转发端口。结论：把 skill 的操作纪律从提示层下沉到机制层。

## 原则

1. **argv 透传**：不发明参数模型，收 ssh 本身的 argv。ssh 有什么功能它就有什么——残缺的包装会被绕过。
2. **薄实现**：零解析、零改写命令内容（转发检测是拒绝的依据，不是改写的依据）。共用在册校验、固定 flag、结果处理与审计。
3. **信息最小化**：agent 只见别名，连接细节由 ssh config 管理，agent 侧零读取。按 alias 或 ssh 精确匹配唯一条目，所有通道派发到该条目的 ssh，跨条目重名（忽略大小写）拒绝。`--allow-once` 不放行已知主机的变体（账号、大小写、尾点）。为免传输时误拆路径，目标使用不含冒号的 SSH Host 别名。
4. **决定权在人**：无弹窗，决策点降级为**拒绝 + 指引**（fail-closed，宁拒不猜）。
5. **CLI 而非 pi 扩展**：走 bash 面则 gate 全程在岗（simple-permission 的 C3/reviewer 看得见每次调用），D5 盲区不存在；跨 agent（Codex/Claude Code）同用一条命令；remote-ops 目录自包含（SKILL.md 判断层 + hosts.json 清单 + bin/ 机制层）。

## 形态

单文件 Python stdlib（`bin/remote-run`，Linux symlink 至 `~/.local/bin`；Windows 用 `bin/remote-run.cmd` 或 `python` 包装脚本）。离线测试用 `REMOTE_{SSH,SCP,RSYNC,PWSH}_BIN` 替身，清单和审计均在临时目录。

下表远程子命令均可在 host 前加 `--json`、`--timeout 秒`。host 后不解析 wrapper 选项。

| 子命令 | 形式 | 行为 |
| --- | --- | --- |
| `exec [--allow-once] <host> [ssh-opts…] -- <argv…>` | ssh 透传 | 选项区（host 与 -- 之间）原样进入 ssh 选项区（-t/-p 可用）；无 -L/-R/-D 则注入 `-o ClearAllForwardings=yes`；有则拒绝并提示手动操作，不回显命令；远端 argv 由远端 shell 按空格重组后重解析，本地引号不透传 |
| `ps [--allow-once] <host> -- <scriptblock>` | PSRP-over-SSH | 本地 pwsh Invoke-Command；无 ssh 选项区/转发面；末参为 `-` 时从 stdin 读 scriptblock；详见下方 ps 车道段 |
| `write [--allow-once] <host> <path>` | stdin 内容 | POSIX 目标，校验后备份并原子替换 |
| `push [--allow-once] [--scp] <host> <local> <remote>` | 上行 | 默认 rsync，可选 scp，均设 `ClearAllForwardings=yes` |
| `pull [--allow-once] [--scp] <host> <remote> <local>` | 下行 | 同上 |
| `doctor [--json] [--compare <目录>]` | 本地自检 | 不联网，不改配置 |
| `probe <host>` | 单机只读 | 仅一台在册主机，禁用 `--allow-once` |
| `list [--json]` | 只读清单 | 文本四列 alias/ssh/shell/role（缺省 `-`）；`--json` 输出完整 hosts 条目数组；不落审计 |

校验规则：`ssh` 为 null 的本机条目不可作为远端；不在册退出码 3；选项区转发退出码 4；write 远端备份失败退出码 9；remote argv 区的 `-L`（如 `git log -L`）是远程命令参数，不构成 ssh 转发；远端退出码透传（2/3/4/9/124 与之重叠，以审计行 `error_code` 区分；powershell 主机子进程 rc≠0 被压成 1，见 powershell-hosts.md 退出码压缩律）。**拒绝也落审计**（note: refused:unregistered / refused:forwarding / refused:nonposix-shell）——探测转发这类事件最需要痕迹。FWD 检测宁宽勿漏：已知误报面为选项区以大写 L/R/D 结尾的自造参数值；漏检由注入的 ClearAllForwardings 兑底（按 ssh_config(5) 覆盖命令行与配置转发）。

**为何转发拒绝而非放行/剥离**：注入 ClearAllForwardings 会废掉转发目的；删参数是静默改写；直接放行则撞端口回归。三个自动方案各有明确伤害，拒绝+指引最诚实。

## 原子写入

`write` 只处理可信目录中的普通文件。先收齐 stdin，目标侧用同目录的 `.<文件名>.remote-run.lock` 私有目录同时加锁和暂存。核对 SHA-256、属主、组、权限后，将旧内容原子保存到 `.bak`，再以同文件系统的 rename 替换目标。相同内容不替换、不覆盖备份。新文件模式 0600。

要求 sh、常用文件工具（含 cp -p、mv、cmp）、GNU/BSD stat、sha256sum 或 shasum。拒绝目标或备份为符号链接、目标有多个硬链接或 setuid/setgid。不保证扩展属性、ACL、断电持久性或与外部写入者互斥。超时先核实实际文件；强杀可能遗留锁目录，确认无写入者再人工处理。

## 自检与探测

- `doctor` 不执行候选程序。检查 PATH 中的 ssh、scp、rsync、pwsh、iconv、tr，清单结构与跨条目 alias/ssh 冲突，审计文件或最近父目录权限。审计仅预检，不创建文件。比较当前副本与 PATH 解析的 remote-run；`--compare` 指定另一份技能根目录。缺可选工具为 warning，关键依赖缺失、清单错误或副本不同为 error。JSON 看 `checks`，有 error 时 rc1。
- `probe` 只执行内置探测，按清单的 ssh 字段连接；POSIX 走 ssh，powershell 走 PSRP。要求已信任的主机密钥和非交互认证。默认 30 秒。只输出固定字段，不回显远端原始日志或清单值。
- `probe.facts` 含 os、release、cpu（逻辑核）、ram（可见总内存）、disk（根文件系统或 Windows 系统盘可用空间）、shell、rsync/pwsh（可用性）。JSON 容量为字节。比对支持整数字节或 KiB/MiB/GiB/TiB、整数核数、布尔值或 yes/no。自由文本不猜测。
- `probe.comparison` 逐项标记 match、different、unlisted（未登记）、unavailable（未取得）、incomparable（不能直接比较）。不修改清单，差异本身不影响 rc。

## 结果与审计

默认透传字节流，无本地时限。非交互调用示例 `remote-run exec --json --timeout 30 host-a -- uptime`。

- `--timeout` 接受正秒数（可小数，最多 4294967 秒），从启动本地客户端起计。write、ps 先收齐输入。超时 rc124，尽力结束本地客户端及子进程。无法保证远端取消。遇到 `outcome_unknown` 保留请求 ID，只读核实，禁止自动重试。
- `--json` 在 stdout 输出一个对象（`schema_version: 1`，含换行 ≤256 KiB）。`ok` 只表示客户端 rc=0。成功时 `error=null`，失败时含 `code`、`message`、`retryable=false`。`list --json` 仍返回完整数组。
- 除 probe 外的远程操作，`stdout`、`stderr` 各含 `text`（UTF-8，非法字节替换）、`bytes`（实收字节数）、`truncated`。每流保留至多 64 KiB 原始数据，超限或 JSON 转义膨胀时取首尾，中间以独行 `…` 隔开。输出可能含敏感信息，不回写审计。

| error.code | 含义 |
| --- | --- |
| `usage` / `config_error` / `input_error` / `launch_error` | 参数、清单、输入、客户端启动错误 |
| `policy_refused` | 政策拒绝，原因见 `note` |
| `outcome_unknown` | 本地超时、中断或管道异常 |
| `transport_error` | SSH rc255，不能排除远端恰好返回 255 |
| `remote_exit` / `backup_failed` | 远端非零退出 / write 备份失败 |
| `unsafe_target` / `write_locked` / `integrity_error` / `replace_failed` | write 路径或权限（10）/ 取锁失败（11）/ 暂存或校验失败（12）/ 替换失败（13） |
| `probe_error` | 探测脚本失败或数据无效 |
| `powershell_error` / `transfer_error` | pwsh 非零 / 传输失败，可能已部分完成 |

`~/.pi/agent/remote-run.jsonl` 每次派发或政策拒绝追加一行。与 JSON 共用 `request_id`、`cmd`、`host`、`rc`、`ms`、`note`、`timeout_s`，另记 `ts`、`error_code`。`host` 仅保留在册普通 alias，未登记主机、地址和连接串记为 `[redacted]`。新行移除 `argv`、`ssh_opts`，不存脚本、路径、输入输出或诊断原文。旧行不改。用法错误、list、note、doctor 不记。审计拒绝符号链接与非常规文件。写入失败告警，不改变操作结果。外部强杀可能缺行。

## PowerShell

本地 pwsh `-NoProfile -Command "Invoke-Command -HostName <host> -ScriptBlock { <text> }"`。传输仍走 ssh（复用密钥），但协议层为 PSRP——对象/编码/退出码在协议层序列化，不经 sshd→PS5.1 翻译层。无 ssh 选项区（pwsh 自管 ssh 通道，无转发面可守）。前置：控制侧 pwsh；目标侧 sshd_config 顶层 `Subsystem powershell <pwsh> -sshs`（不能落 Match 块内）。退出码语义：scriptblock 内 exit N 与 exit $LASTEXITCODE 均透不出（实测 rc=0）——真 rc 经输出对象带回（`& script; Write-Output "EXITCODE=$LASTEXITCODE"`）或用 exec 车道尾缀形态；rc=1 唯一驱动是错误流（cmdlet 失败/throw/Write-Error）；开括号不配对 = 静默 rc=1 无诊断。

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
rsync -av src/ host-b:/srv/staging/          # MANDATE 命中 → remote-run push host-b src/ /srv/staging/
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
