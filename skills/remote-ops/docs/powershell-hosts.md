# PowerShell 主机（hosts.json shell: powershell）

按需加载：目标机 `shell` 为 powershell 时再读本文；POSIX 远端不需要。
操作纪律与 remote-run 用法见 [SKILL.md](../SKILL.md)。

### 常见坑

- 别用 `$host` 等自动变量作变量名：`$host`、`$input`、`$args`、`$error`、`$home` 是 PowerShell 自动变量，赋值报错或行为不符预期；改用 `$targetHost` 等名。
- 多行脚本不要塞进 `-Command` 内联串：用 `remote-run ps` 的 scriptblock（含引号/换行时用 stdin：`remote-run ps <host> -- - <<'EOF' … EOF`，免 bash 单引号层），或 push 成 `.ps1` 后 `pwsh -NoProfile -File <路径>` 执行；跨 bash/PowerShell 两层的引号、`$` 与换行极易出错。
- PS 单引号是字面量（不展开 `$var`，内部单引号写 `''`），需展开用双引号；bash 单引号包裹 PS 代码时，PS 双引号不要写 `\"`（PS 反斜杠非转义符），用反引号或双写。
- `-Command` 内联 rc 不可信；需要真实退出码时用 ssh 兼容层 `-File <路径> '; exit $LASTEXITCODE'`（PSRP scriptblock 的 `exit N` 也不透出，见下文）。

### PSRP 车道（remote-run ps，深操作首选）

`remote-run ps <host> -- <scriptblock>` = 本地 pwsh `Invoke-Command -HostName`，传输仍走 ssh
（复用密钥），但协议层为 PSRP：对象序列化、无码页翻译、5.1 完全不参与。2026-11-27 实测：
对象管道保真（ssh 通道「字段全空」的同款命令返回真实值）、对象管道无码页翻译、
stderr 为 ConciseView 单行（前缀=cmdlet/异常名，可 grep 判错）。注意 scriptblock 里调用
Git Bash/Python 等原生命令时，PowerShell 仍按控制台码页解码其输出：中文需设标准头（见下）。

- 前置（一次性）：目标侧 sshd_config **顶层**加 `Subsystem powershell <pwsh全路径> -sshs`
  （不能落在 Match 块内；host-b 已配，备份 C:\ProgramData\ssh\sshd_config.bak-psrp）；控制侧装 pwsh
- 退出码语义：scriptblock 内 `exit N` 与 `exit $LASTEXITCODE` 均透不出（实测 rc=0）——要真实 rc
  用 ssh 兼容层尾缀形态；或 scriptblock 内判 `$LASTEXITCODE` 并经输出对象带回
  （如 `& script; Write-Output "EXITCODE=$LASTEXITCODE"`）
- 触远端后 rc=1 ⇔ 错误流有内容：stderr 为 ConciseView 单行（前缀=cmdlet/异常名，可 grep 判错；
  CategoryInfo/FullyQualifiedErrorId 属性级判据需 scriptblock 内 catch `$_`）；本地解析失败
  （开括号不配对）同样 rc=1 但 stderr 空，见上
- 开括号不配对 = 静默 rc=1 零诊断（未触远端）；闭括号不配对 = ParserError 可见但暴露包装命令；
  嵌套配对、多行 scriptblock 均正常
- scriptblock 实用上限 ≈127KB（本地 execve 单参 MAX_ARG_STRLEN；超限 bash 层
  `Argument list too long` rc126，无审计无网络）——大脚本走 push 脚本 `& D:/project-a/x.ps1`；
  审计行全长记录 scriptblock，超大块会膨胀审计卷
- 外部 timeout/Ctrl-C：远端即刻取消、无孤儿，部分副作用保留；本地无审计行（审计在子进程返回后写）
- 标准头：调原生命令（Git Bash/Python）或需干净中文输出时，脚本开头加
  `[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false); $PSStyle.OutputRendering='PlainText'`
  （后者去掉报错里的 ANSI 色码）；纯 cmdlet 对象管道可不加
- 免引号：`remote-run ps <host> -- - <<'EOF' … EOF` 从 stdin 读 scriptblock（审计仍记全文）
- 延迟：每次 ps 都要本地 pwsh 启动 + SSH/PSRP 握手，小脚本实测中位 ~4–6s；多个只读查询
  合并进同一 scriptblock，别拆成多次调用
- bash↔PS 两层引号实践（引号字符本身活着上 wire，协议层不改写）：bash 单引号包裹下，PS 内嵌
  双引号勿用 `\"`（PS 反斜杠非转义符，会提前闭合），用反引号转义或双写；PS 单引号走 dance
  `''"'"''`；写完核对审计行 argv（即 wire 原文）
- 并发安全：多 ps 同时发起实测正常，审计按 ts 区分
- 回传对象带 PSComputerName/RunspaceId 反序列化附加属性，比对时忽略即可
- 选型：探测/深操作/管道分析用 ps；文件传输用 push/pull；rc 敏感的短命令用兼容层尾缀形态

### ssh 兼容层（仅救急/接线/rc 敏感命令）

PSRP 未接线的机器、PSRP 故障、或需要真实退出码时才用。翻译层陷阱全集
（引号法则/压缩律细节/编码矩阵/特殊字符表）已退役，见 git 历史；本层只
保留下列形态，不再扩展：

1. 直传查询（无引号/管道/$/括号）：tasklist、systeminfo、fsutil、ipconfig、`dir 'C:\path'`。
   PS5.1 输出 GBK+CRLF：`| iconv -f GBK -t UTF-8 | tr -d '\r'` 后再过滤
2. rc 敏感短命令：`exec -- pwsh -NoProfile -File '<D:\x.ps1>' '; exit $LASTEXITCODE'`
   （bash 单引号保 $）。**退出码压缩律**：外包子进程 rc≠0 一律压成 1，尾缀才透传；脚本内 cmdlet
   失败不进 rc（判错读 stderr）；rc=0 且空输出 = 假成功，换路。**-Command 内联形态 rc 不可作
   判据**：Select -First 早停可留假 rc=1（stderr 空）、Write-Error 经 PS5.1 包装后假 rc=0
   ——rc 敏感一律 -File+尾缀
3. 多语句 = push 脚本 + `pwsh -NoProfile -File 'D:\project-a\x.ps1'`（反斜杠路径本地单引号，
   裸 \ 被 bash 吃）；用完 `pwsh -Command Remove-Item D:/project-a/x.ps1`（正斜杠免引号）

接线/救急（PSRP 故障时）：subsystem 行修复见上方前置；配置 C:\ProgramData\ssh\sshd_config
（备份 .bak-psrp），改后 `Restart-Service sshd`——exec 通道是 admin 全权 token 且连接子进程
存活，可直发；计划任务方式重启则必须 `-RunLevel Highest`（见长驻节）。

### 传输（rsync 通道 / --scp 通道）

- 路径形态：rsync 用 MSYS 形式（/d/project-a），--scp 用 D:/ 形式；远端路径一律绝对
  （rsync -s 下远端 ~ 不展开，写 ~/x 会落成字面路径）
- 目录自动建：rsync 只建"最后一级"，scp 一级都不建（多级先
  `exec -- pwsh -Command New-Item -ItemType Directory -Force D:/x/y`）
- 尾斜杠（rsync）：文件源 有/=进目录、无/=按目标名落文件；目录源 无/=嵌源目录名、有/=平铺
- 排障：push rc=23=本地源缺；push rc=3=远端父目录缺；pull rc=1+Broken pipe=远端文件不存在；
  exec rc=255+`exec request failed`=单参总量超 ~32KB（拆参或走 ps/push）
- 空格/中文文件名：rsync 通道内置 --protect-args；scp 走 SFTP 亦 OK；方括号名直接写勿转义

### 长驻任务（计划任务）

job.ps1 把逻辑包进 main 函数、末行 `main *> D:\project-a\job.log`（裸 `*>` 不是独立语句必报错；
症状=任务结果 0 但无日志，假成功），push 上去，注册（程序名必须全路径，裸名启动即报
0x80070002；全路径用 `(Get-Command pwsh).Source` 查取；注册可经 ps 车道 scriptblock 或 exec）：
`Register-ScheduledTask pi-job -Action (New-ScheduledTaskAction <pwsh全路径> -Argument '-NoProfile -File D:\project-a\job.ps1') -Force`
`Start-ScheduledTask pi-job`
状态 `Get-ScheduledTaskInfo pi-job`（LastTaskResult 267009=运行中，0=成功，其余=退出码，实测脚本 exit 3 → 3）；
日志 `Get-Content D:\project-a\job.log -Tail 20`；用完 `Unregister-ScheduledTask pi-job -Confirm:$false`

- 注册 `-Force` = 静默覆盖同名任务（后者生效，无提示无确认），防误覆盖靠改名
- 任务默认 RunLevel=Limited：服务控制类（Restart-Service 等）需注册时加 `-RunLevel Highest`，
  否则权限失败是非终止错误、脚本仍 rc=0（2026-11-27 实测）；exec 通道是 admin 全权 token，
  写 ProgramData 不受影响
- 任务默认 cwd=C:\Windows\System32（实测）：staging 产出一律绝对路径，或脚本内 Set-Location
- 日志在 `*>` 管道建立时即创建：日志存在 ≠ 完成，完成判据只能用 LastTaskResult≠267009
- `*>` 收编 Output/Host/Warning/Error 四流；默认抑制的 Verbose/Debug 不入日志；脚本可尾部
  自删（Remove-Item $PSCommandPath），互调路径用 $PSScriptRoot
- 存在性通配 `Get-ScheduledTask pi-*` 无匹配时 rc0 空输出（有效"空"答案，非假成功；严格核对
  走 `schtasks /query /fo csv` 全量本地过滤）；Unregister 不存在任务抛 CimJobException（可 catch）

### 审计

~/.pi/agent/remote-run.jsonl（Windows：%USERPROFILE%\.pi\agent\remote-run.jsonl；每次 exec/write/ps/push/pull 含政策性拒绝写一行；list 与 note、用法错误不落；
pull 行 argv 与 CLI 同序）
