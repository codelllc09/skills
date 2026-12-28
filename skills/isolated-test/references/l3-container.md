# L3 · 一次性 Linux 容器

换发行版或依赖树时选用。优先本地 rootless Podman。确认客户端在本机、当前用户和预期存储上运行。远端服务或 Docker Desktop 内的 Linux VM 不能用本机命名空间编号做比较。

## 离线模板

先核对选定镜像的来源、架构、完整 ID、入口、卷和环境。`IMAGE_ID` 为本地 64 位十六进制 ID。`PARENT` 为私有临时父目录，`S` 为 Skill 目录，`CASE_FILE` 为受信的合成测试脚本。模板只对新建的副本加 SELinux 私有标签 `:Z`，不用真实项目、HOME 或共享缓存。镜像须有 Bash、env 及探针所需 Linux 工具。

```bash
set -eu
umask 077
[[ $IMAGE_ID =~ ^[a-f0-9]{64}$ && $PARENT == /* && $PARENT != *:* && -O $PARENT && -d $PARENT ]]
[[ $(realpath -e -- "$PARENT") == "$PARENT" && $(stat -c %a -- "$PARENT") == 700 ]]
STAGE=$(mktemp -d -- "$PARENT/isolated-case.XXXXXXXX")
input_id=$(stat -Lc '%d:%i' -- "$STAGE")
install -m 0400 -- "$S/scripts/probe.sh" "$STAGE/probe.sh"
install -m 0400 -- "$CASE_FILE" "$STAGE/case.sh"
name="isolated-test-$(cat /proc/sys/kernel/random/uuid)"
printf 'instance=%s\n' "$name"
ns=("ISO_PARENT_WORKSPACE=$input_id")
for k in mnt pid ipc net; do
  id=$(stat -Lc %i "/proc/self/ns/$k")
  ns+=("ISO_PARENT_${k^^}=$id")
done
rc=0
podman --remote=false container run --rm --name "$name" --pull=never \
  --network=none --no-hosts --http-proxy=false --read-only --image-volume=ignore \
  --userns=keep-id --cap-drop=all --security-opt=no-new-privileges \
  --pids-limit=96 --cpus=1 --memory=384m --timeout=60 \
  -v "$STAGE:/workspace:ro,Z" -w /workspace --entrypoint /usr/bin/env "$IMAGE_ID" \
  -i PATH=/usr/bin:/bin HOME=/tmp LANG=C.UTF-8 "${ns[@]}" /bin/bash -ec '
    bash /workspace/probe.sh --expect L3 --network isolated
    exec /bin/bash -eo pipefail /workspace/case.sh
  ' || rc=$?
state=0
podman --remote=false container exists "$name" || state=$?
[[ $state == 1 ]] || { echo "cleanup unverified" >&2; exit 125; }
[[ ! -L $STAGE && $(stat -Lc '%d:%i' -- "$STAGE") == "$input_id" ]]
unlink "$STAGE/probe.sh"
unlink "$STAGE/case.sh"
rmdir "$STAGE"
exit "$rc"
```

这是独立脚本片段。意外中断后先核对实例已退出和暂存身份，再清理创建的文件。不能保留输入设备号和 inode 的后端不套用本模板。示例配额按任务调节。在入口中核对生效的 cgroup、挂载和所需防护，重要结果从程序输出或本轮独占的单独交付目录取回。探针与命令共用实例，目标日志可伪造 PASS，另核对运行时记录和退出码。需中断恢复时记录完整容器 ID 与任务标签，清理前比对，不能按名称批量处理。

## 例外

- **需要联网**　为已获准的网络显式更换运行时和探针两处配置。已有私有测试网用 `--network=网络名` 和探针 `--network private`，另验该网络的出口与允许目标。必须与本机同网优先 [L2 host](l2-bwrap.md)。Linux 容器选 `--network=host` 时探针也须用 `--network host`，另核对 DNS、代理和宿主端点暴露。禁止自动开放端口。
- **需要嵌套防护**　加 `--require-nested` 单独检查 bwrap、socat、rg 和实际创建命名空间的能力。工具齐备仍须运行目标自己的防护自检。失败时停止，不自动加特权或关 seccomp、SELinux。
- **Docker**　使用 `docker container run`、`docker container inspect` 核对实际配置。Podman 专用参数不能直接照搬。检查 Docker 客户端代理注入、用户映射、镜像卷与入口，无法满足同一约束则停止。Docker、L3 原生 GUI 和私有网策略需另测。
