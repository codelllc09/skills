---
name: remote-ops
description: 远程设备清单与操作指南。需 ssh/rsync/scp 操作远程主机（含 Windows/PowerShell 深操作）时适用；纯本机任务不适用。需要 ssh 时禁止读 ~/.ssh/*（含 config），一律走该 skill。
license: MIT
---

## 红线

- 禁止读 `~/.ssh/*`（含 `~/.ssh/config`；Windows：`%USERPROFILE%\.ssh\*`）：不使用 cat/ls/Python 等任何方式读取，也不写入或修改（ssh config 由用户维护）；即使只为找主机、端口或密钥也不行。已登记主机的 ssh/scp/rsync 一律走 `remote-run`，不裸 ssh（git over ssh、ssh-keygen/add/agent、localhost、首次接管装机等豁免见 `remote-run note`）。
- 主机清单唯一来源是 `~/.config/remote-ops/hosts.json`（Windows：`%USERPROFILE%\.config\remote-ops\hosts.json`），本机私有、不入库，模板 `hosts.example.json`，存为 UTF-8。格式 `{"updated": "YYYY-MM-DD", "hosts": [ {...} ]}`，`hosts` 是数组。列主机用 `remote-run list`，不要猜结构。快照以现场探测为准；机器变动时更新；新机器入列 = 用户加 ssh config Host + hosts.json 加条目；各主机实况（key/pwsh/rsync 路径）记在条目字段里。

## 依赖

控制侧：python3（Windows 亦可用 `python`；stdlib 单文件，零第三方）；`ssh`/`scp`/`rsync` 客户端；`pwsh` 7+ 仅 ps 车道（PATH 可达）；兼容层输出处理需 `iconv`/`tr`。安装：Linux = `bin/remote-run` symlink 至 `~/.local/bin`；Windows = 把 `bin` 加入 PATH 用 `remote-run.cmd`，或 Git Bash 包装脚本 `exec python <skill>/bin/remote-run "$@"` 放进 `~/.local/bin`。

目标侧：POSIX = sshd + 任意 POSIX shell（rsync 缺则 push/pull --scp）；Windows = OpenSSH sshd + PS5.1 默认 shell（兼容层）或 pwsh 7+（ps 车道，需 sshd_config powershell 子系统，接线见 powershell-hosts.md）。

## 外派判断

- 不主动外派：用户要求才外派，派给哪台也由用户定
- 用户定目标后：素材 rsync → 目标机 `staging` → tmux 里跑 → 工件 rsync 回
- 外网受限机看 `network` 字段

## 操作纪律

远程操作一律走 `remote-run`（bin/ → ~/.local/bin/remote-run），不裸 ssh。内置：

- 在册校验：不在册拒绝；`--allow-once` 逃生门仅在 host 前的 wrapper 区生效
- 自动 ClearAllForwardings：ssh 选项区显式带 -L/-R/-D 则拒绝并指引终端手动执行
- 政策性拒绝必落审计 JSONL；用法错误与 note 不落审计（agent 手抖非政策事件）

```text
remote-run exec [--allow-once] <host> [ssh-opts…] -- <remote argv…>  # ssh 透传；-t/-p 等放 host 与 -- 之间；argv 空=交互会话（rc0）；远端 argv 由远端 shell 按空格重组后重解析，本地引号不透传；复合命令可靠形态：exec <host> -- sh -c "'<脚本>'"（naive sh -c 'exit 9' 会 rc0 假成功）
remote-run write [--allow-once] <host> <path>          # stdin 写入，先备份（仅 POSIX 远端 shell）；路径一律字面绝对路径（不含 ~/$VAR；含空格文件名安全，引号只包空格段）
remote-run push [--allow-once] [--scp] <host> <local> <remote>   # rsync 上行（staging）;--scp 走 scp 通道（远端无 rsync 时）;rsync 通道远端路径一律绝对路径（-s 下 ~/变量不展开，且未引号 ~ 在本地先展开——跨用户名主机必错）；--scp 通道 ~ 或绝对路径均可（远端侧展开）
remote-run pull [--allow-once] [--scp] <host> <remote> <local>   # rsync 下行（工件回传）;--scp 同上；远端路径要求同 push
remote-run ps [--allow-once] <host> -- <scriptblock 文本…>  # PSRP 车道（协议层序列化绕开翻译层；需控制侧 pwsh+目标侧 powershell 子系统；末参 - 从 stdin 读）
remote-run list [--json]                               # 列出主机（每行四列 alias/ssh/shell/role，缺省 -）；--json 输出完整 hosts 数组；与 note 同不落审计
remote-run note                                        # 输出 PI_SP_ENV_NOTES 判例行
```

- 免引号脚本：POSIX `exec <host> -- sh -s <<'EOF' … EOF`；PowerShell `ps <host> -- - <<'EOF' … EOF`（stdin 透传）
- 退出码：2 用法/不支持，3 不在册，4 需人工转发，9 write 远端备份失败；其余为远端透传（与 2/3/4/9 有重叠，以审计行 cmd/argv 区分；powershell 主机子进程 rc≠0 压成 1，见其文档退出码压缩律）
- write 仅支持 POSIX 远端 shell（hosts.json 可选 `shell` 字段：powershell 即拒；posix/sh/bash/dash/ksh/zsh 或缺省则可）

## PowerShell 主机（hosts.json shell: powershell）

深操作首选 `remote-run ps`（PSRP 车道：协议层对象保真，不经 5.1 翻译层）。ssh 兼容层（救急/接线/rc 敏感命令）、传输排障、计划任务长驻法，见 [docs/powershell-hosts.md](docs/powershell-hosts.md)。

## 判断类纪律

- hosts.json 里 note 标"共享"的机器：长任务进 tmux、别占满核、动目录前看清属主
- 新机器接管正道：密码通道装 key → 验证免密 → 焚毁密码（ssh-run 助手或 sshpass+keyring 同型自建）
- 远端递归删除拆成单文件 rm + rmdir 两步（父环境安全网对递归删除一刀切；子代理/无钩子环境不受拦，拆步仍是纪律）

