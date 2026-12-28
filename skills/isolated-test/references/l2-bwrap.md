# L2 · 单次 bubblewrap

`S` 是本 Skill 目录。在不含秘密、控制端点或其他任务数据的项目副本中运行。每次调用都是新实例。网络、输出、显示和限额等单值参数各指定一次。需保留文件时先选外部 `--out`，下例只做临时验证。

```bash
bash "$S/scripts/check-deps.sh" --tier L2 &&
bash "$S/scripts/run-l2.sh" --json --timeout 60 -- bash -euc '
  test -r ./README.md
  cp ./README.md "$TMPDIR/input"
  cmp ./README.md "$TMPDIR/input"
'
```

## 先选网络

| 需求 | 启动参数 | 实际验证 |
|---|---|---|
| 单测、本地服务、浏览器回环 | 默认 `--network isolated` | 网络命名空间不同，仅回环，无外部路由。服务端监听回环和动态端口，在同一命令内等就绪、发请求、验响应 |
| 宿主本地服务、相同路由、VPN 或出口 | `--network host`，旧名 `--share-net` | 与启动进程的网络命名空间相同。挂载可用的 hosts、解析器、NSS 与系统证书。用获准的目标验证所需 DNS、连接和业务响应 |
| 仅需特定外联或多节点，仍要隔开宿主 | [L3 独立网络](l3-container.md) | 核对成员、路由、防火墙、出口和允许目标。单独 netns 不保证限制目的地 |

共享网络让程序可访问宿主回环、局域网及抽象 Unix 套接字。仅在任务确需且范围获准时使用，不默认传代理。另加 `--inherit-proxy` 只继承 HTTP(S)、ALL、NO_PROXY 的大小写变量，可能包含凭据。不得把值写入日志。系统代理、证书私钥、认证会话和解析服务的私有 socket 不随之共享。外层在 WSL、容器或其他沙箱时，“宿主”指该启动进程，先确认它的网络就是目标网络。

同网示例。由调用者给定已授权的测试地址 `URL`，只读取状态码，按用例另验正文。无网络需求时不运行。

```bash
bash "$S/scripts/check-deps.sh" --tier L2 --network host &&
bash "$S/scripts/run-l2.sh" --json --network host -- \
  curl --max-time 10 --fail --silent --show-error -o /dev/null -w '%{http_code}\n' -- "$URL"
```

## 输入与交付

- 当前目录在相同路径只读挂载。`--ro PATH` 追加只读工具或文件。输入含 socket、FIFO、设备时拒绝。只读不保密，符号链接可指向沙箱中其他路径。不要挂真实 HOME、凭据、用户缓存、宿主服务或正在变化的树。
- HOME、TMPDIR、各 XDG 目录独立。临时构建先复制所需文件到 `$TMPDIR`。目标可读 `ISO_WORKSPACE` 和 `ISO_ALLOW_NET`（隔离为 0，同网为 1），保留常规 `TERM` 名称。
- 探针和显示启动只用系统工具。目标 PATH 另保留调用方已列入 PATH、且位于显式 `--ro` 目录内的工具路径。项目内工具也要显式指定，如 `--ro ./tools`，或直接用路径调用。
- 探针和显示检查通过后，才向目标转发管道或重定向的 stdin。宿主终端和日志文件描述符不传入。目标的 stdout、stderr 通过管道转发到启动器 stderr，stdout 只给[控制结果](report.md)。须单独取业务输出时，在目标内重定向到 `$ISO_OUT` 下的文件。
- `--out DIR` 将已有、空、当前用户独占写权限的目录映射为 `$ISO_OUT`。它在清理范围外。`--rw DIR` 同样要求独立空目录，保留原绝对路径。两者均独占写入，用 `--bind-fd` 固定目录身份。同一输入可并发只读，拒绝与活跃写目录重叠。文件锁只协调遵守本约定的启动器。禁止与源码、其他挂载或运行根重叠。拒绝路径链接，不自动创建缺失挂载。
- 默认清理临时 `$ISO_OUT`。`--keep` 仅保留磁盘工作区，L2 的 `/tmp`、进程和终端输出不保留。保存原始控制结果供[手动回收](verify.md)。仅用 `--keep` 时产物在 `run_dir/out/`，同时指定 `--out` 则写到外部。复用前先审核并复制到独立目录再只读挂载。
- 默认无宿主显示、会话总线、SSH Agent、GPU。图形交互见 [GUI](gui.md)。仅确需时按授权指定 `--gpu /dev/dri/renderD…`，设备可见性不能证明加速有效。
- `--cpus N` 限定初始 CPU 亲和性，默认 1。`--timeout 秒` 默认 900，计时从后端启动前开始，不含输入遍历。`--max-file-mib N` 限单文件。私有 `/tmp` 为 64 MiB tmpfs，大文件写磁盘上的 `$TMPDIR`。硬内存、进程和总磁盘配额需另外验证。见[依赖与资源](dependencies.md)。

迁移旧脚本时，把 `--rw "$PWD/产物目录"` 换成项目外的新空目录 `--out "$DEST"`，让目标写 `$ISO_OUT`。下轮可用 `--ro "$DEST"` 读取。不要依赖项目内的 `.iso` 或把 [ISO_ROOT](dependencies.md) 放入项目。

## TUI

在沙箱内用 `tmux -S "$XDG_RUNTIME_DIR/test.sock" -f /dev/null` 固定私有服务端，以下每条指令都带此前缀。用 `new-session -d -s owned` 启动，`capture-pane -p -t =owned:` 轮询预期提示。用 `send-keys -t =owned: -l` 发送字面文本，单独发 Enter。检查面板与业务退出码，再 `kill-session -t =owned`。同实例有其他任务时确认它们仍在。不要连接默认 tmux 或全局关闭服务。
