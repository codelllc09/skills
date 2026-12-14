#!/usr/bin/env bash
# 隔离探针：只读。默认打印 key=value；--expect 档位时断言，失败非零退出。
# 用法: probe.sh [--expect L1|L2|L3|L4] [--allow-net] [--from <file>]
# --from 读取已保存的探针输出，只跑断言（用于确定性测试）。
set -u

EXPECT=""
ALLOW_NET=0
FROM=""
while [ $# -gt 0 ]; do
	case "$1" in
		--expect) EXPECT=${2:-}; shift 2 ;;
		--allow-net) ALLOW_NET=1; shift ;;
		--from) FROM=${2:-}; shift 2 ;;
		-h|--help) sed -n '2,4p' "$0"; exit 0 ;;
		*) echo "unknown: $1" >&2; exit 2 ;;
	esac
done
case "$EXPECT" in ""|L1|L2|L3|L4) ;; *) echo "bad tier: $EXPECT" >&2; exit 2 ;; esac

emit() { printf '%s=%s\n' "$1" "$2"; }

if [ -n "$FROM" ]; then
	if [ ! -r "$FROM" ]; then
		echo "cannot read: $FROM" >&2
		exit 2
	fi
	TIME=""; PLATFORM=""; KERNEL=""; KREL=""; USER_V=""; HOME_V=""; HOME_ENTRIES=""; HOME_WRITABLE=""
	CWD=""; WORKSPACE=""; PID1=""; ROOTFS=""; ENV=""; BWRAP=""; SOCAT=""; PODMAN=""; VIRSH=""; EGRESS=""
	while IFS= read -r line; do
		line=${line%$'\r'}
		case "$line" in ''|'#'*) continue ;; esac
		k=${line%%=*}
		v=${line#*=}
		case "$k" in
			time) TIME=$v ;;
			platform) PLATFORM=$v ;;
			kernel) KERNEL=$v ;;
			kernel_release) KREL=$v ;;
			user) USER_V=$v ;;
			home) HOME_V=$v ;;
			home_entries) HOME_ENTRIES=$v ;;
			home_writable) HOME_WRITABLE=$v ;;
			cwd) CWD=$v ;;
			workspace) WORKSPACE=$v ;;
			pid1) PID1=$v ;;
			rootfs) ROOTFS=$v ;;
			env) ENV=$v ;;
			bwrap) BWRAP=$v ;;
			socat) SOCAT=$v ;;
			podman) PODMAN=$v ;;
			virsh) VIRSH=$v ;;
			egress) EGRESS=$v ;;
		esac
	done < "$FROM"
else
	TIME=$(date -Is)
	PLATFORM=linux
	case "${OSTYPE:-}" in msys*|cygwin*) PLATFORM=windows ;; esac
	if [ "$PLATFORM" = windows ]; then
		echo "✗ probe.sh 不支持 Windows 原生（Git Bash/MSYS）；Windows 原生用 scripts/probe.ps1，Linux 隔离进 WSL 跑 probe.sh" >&2
		exit 2
	fi
	if [ "$PLATFORM" = linux ] && { [ -n "${WSL_DISTRO_NAME:-}" ] || grep -qi microsoft /proc/version 2>/dev/null; }; then
		PLATFORM=wsl
	fi
	KERNEL=$(uname -srm)
	KREL=$(uname -r)
	USER_V=$(id -un)
	HOME_V=$HOME
	HOME_ENTRIES=missing
	if [ -d "$HOME" ]; then
		HOME_ENTRIES=$(find "$HOME" -mindepth 1 -maxdepth 1 2>/dev/null | wc -l | tr -d ' ')
	fi
	[ -w "$HOME" ] && HOME_WRITABLE=yes || HOME_WRITABLE=no
	CWD=$(pwd)
	[ -d /workspace ] && WORKSPACE=present || WORKSPACE=absent
	PID1=$(cat /proc/1/comm 2>/dev/null || echo unknown)
	ROOTFS=$(findmnt -rno FSTYPE / 2>/dev/null || echo unknown)

	ENV=host
	if [ "$PID1" = bwrap ]; then
		ENV=bwrap
	elif [ -f /.dockerenv ] || [ -f /run/.containerenv ]; then
		ENV=container
	elif grep -qaE 'docker|podman|libpod' /proc/1/cgroup 2>/dev/null; then
		ENV=container
	elif [ -n "${WSL_DISTRO_NAME:-}" ] || grep -qiE 'microsoft|wsl' /proc/version 2>/dev/null; then
		ENV=wsl
	elif command -v systemd-detect-virt >/dev/null 2>&1; then
		v=$(systemd-detect-virt 2>/dev/null || true)
		case "$v" in none|'') ;; *) ENV=vm ;; esac
	elif [ -r /sys/class/dmi/id/product_name ]; then
		case "$(cat /sys/class/dmi/id/product_name 2>/dev/null)" in
			*QEMU*|*KVM*|*VirtualBox*|*VMware*) ENV=vm ;;
		esac
	fi

	BWRAP=absent
	if command -v bwrap >/dev/null 2>&1; then
		BWRAP=$(bwrap --version 2>/dev/null || echo present-unavailable)
	fi
	command -v socat >/dev/null 2>&1 && SOCAT=present || SOCAT=absent
	if command -v podman >/dev/null 2>&1; then
		v=$(podman --version 2>/dev/null || true)
		PODMAN=${v:-present-unavailable}
	else
		PODMAN=absent
	fi
	if command -v virsh >/dev/null 2>&1; then
		v=$(virsh --version 2>/dev/null || true)
		VIRSH=${v:-present-unavailable}
	else
		VIRSH=absent
	fi
	EGRESS=unknown
	if command -v curl >/dev/null 2>&1; then
		if curl -m 2 -sI https://example.com >/dev/null 2>&1; then
			EGRESS=open
		else
			EGRESS=blocked
		fi
	fi
fi

emit time "$TIME"
emit platform "$PLATFORM"
emit kernel "$KERNEL"
emit kernel_release "$KREL"
emit user "$USER_V"
emit home "$HOME_V"
emit home_entries "$HOME_ENTRIES"
emit home_writable "$HOME_WRITABLE"
emit cwd "$CWD"
emit workspace "$WORKSPACE"
emit pid1 "$PID1"
emit rootfs "$ROOTFS"
emit env "$ENV"
emit bwrap "$BWRAP"
emit socat "$SOCAT"
emit podman "$PODMAN"
emit virsh "$VIRSH"
emit egress "$EGRESS"
[ -n "$EXPECT" ] && emit expect "$EXPECT"

fail=0
ok() { echo "assert: $1 ok"; }
bad() { echo "assert: $1 FAIL ($2)"; fail=1; }
skip() { echo "assert: $1 skip ($2)"; }

case "$EXPECT" in
L1)
	max=${ISO_HOME_MAX:-2}
	case "$HOME_ENTRIES" in
		''|missing) bad "L1 home_entries<=$max" "missing" ;;
		*) if [ "$HOME_ENTRIES" -le "$max" ]; then ok "L1 home_entries<=$max"; else bad "L1 home_entries<=$max" "got $HOME_ENTRIES"; fi ;;
	esac
	[ "$HOME_WRITABLE" = yes ] && ok "L1 home writable" || bad "L1 home writable" "$HOME_WRITABLE"
	;;
L2)
	if [ "$ENV" = bwrap ]; then
		ok "L2 env=bwrap (pid1=$PID1)"
	else
		bad "L2 env=bwrap" "got $ENV (pid1=$PID1)"
	fi
	if [ "$ALLOW_NET" = 1 ]; then
		skip "L2 egress=blocked" "--allow-net"
	elif [ "$EGRESS" = blocked ]; then
		ok "L2 egress=blocked"
	else
		bad "L2 egress=blocked" "got $EGRESS"
	fi
	;;
L3)
	if [ "$ENV" = container ]; then
		ok "L3 env=container (pid1=$PID1)"
	else
		bad "L3 env=container" "got $ENV (pid1=$PID1)"
	fi
	if [ "$ALLOW_NET" = 1 ]; then
		skip "L3 egress=blocked" "--allow-net"
	elif [ "$EGRESS" = blocked ]; then
		ok "L3 egress=blocked"
	else
		bad "L3 egress=blocked" "got $EGRESS"
	fi
	[ "$BWRAP" = absent ] && echo "note: bwrap=absent（容器边界仍在；需逐命令沙箱时停止）"
	;;
L4)
	if [ "$ENV" = vm ]; then
		ok "L4 env=vm"
	else
		bad "L4 env=vm" "got $ENV"
	fi
	if [ -n "${ISO_HOST_KERNEL:-}" ]; then
		if [ "$KREL" != "$ISO_HOST_KERNEL" ]; then
			ok "L4 kernel differs ($KREL)"
		else
			bad "L4 kernel differs" "same as host $KREL"
		fi
	fi
	;;
esac

if [ -n "$EXPECT" ]; then
	if [ "$fail" -eq 0 ]; then
		echo "RESULT=PASS tier=$EXPECT"
		exit 0
	fi
	echo "RESULT=FAIL tier=$EXPECT"
	exit 1
fi
