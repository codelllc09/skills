#!/usr/bin/env bash
# 按档检查隔离依赖：只读。用法: check-deps.sh [--tier L1|L2|L3|L4]
# 无参数：打印四档可用性，始终退出 0；--tier：该档可用退出 0，否则 1。
set -u

TIER=""
while [ $# -gt 0 ]; do
	case "$1" in
		--tier) TIER=${2:-}; shift 2 ;;
		-h|--help) sed -n '2,4p' "$0"; exit 0 ;;
		*) echo "unknown: $1" >&2; exit 2 ;;
	esac
done
case "$TIER" in ""|L1|L2|L3|L4) ;; *) echo "bad tier: $TIER" >&2; exit 2 ;; esac

platform=linux
case "${OSTYPE:-}" in msys*|cygwin*) platform=windows ;; esac
if [ "$platform" = linux ]; then
	if [ -n "${WSL_DISTRO_NAME:-}" ] || grep -qi microsoft /proc/version 2>/dev/null; then
		platform=wsl
	fi
fi
echo "platform=$platform"
if [ "$platform" = windows ]; then
	for t in L1 L2 L3 L4; do
		[ -n "$TIER" ] && [ "$TIER" != "$t" ] && continue
		echo "$t=unsupported:windows-native"
	done
	[ -n "$TIER" ] && exit 1
	exit 0
fi

need() { command -v "$1" >/dev/null 2>&1; }
tmo() { if need timeout; then timeout 5 "$@"; else "$@"; fi; }

check_l1() {
	miss=""
	for c in bash env mktemp find cat; do need "$c" || miss="$miss $c"; done
	[ -z "$miss" ] && echo ok || echo "missing:${miss# }"
}

check_l2() {
	need bwrap || { echo "missing:bwrap"; return; }
	if bwrap --die-with-parent --unshare-all --ro-bind /usr /usr \
		--symlink usr/bin /bin \
		--symlink usr/lib /lib --symlink usr/lib64 /lib64 \
		--proc /proc --dev /dev /bin/true >/dev/null 2>&1; then
		echo ok
	else
		echo "unusable:bwrap-userns"
	fi
}

check_l3() {
	if need podman; then
		tmo podman info >/dev/null 2>&1 && echo ok:podman || echo "unusable:podman"
	elif need docker; then
		tmo docker info >/dev/null 2>&1 && echo ok:docker || echo "unusable:docker"
	else
		echo "missing:podman,docker"
	fi
}

check_l4() {
	need virsh || { echo "missing:virsh"; return; }
	tmo virsh -c qemu:///session list --all >/dev/null 2>&1 && echo ok:qemu-session || echo "unusable:libvirt-session"
}

for t in L1 L2 L3 L4; do
	[ -n "$TIER" ] && [ "$TIER" != "$t" ] && continue
	case "$t" in
		L1) v=$(check_l1) ;;
		L2) v=$(check_l2) ;;
		L3) v=$(check_l3) ;;
		L4) v=$(check_l4) ;;
	esac
	echo "$t=$v"
done

if [ -n "$TIER" ]; then
	case "$v" in ok*) exit 0 ;; *) exit 1 ;; esac
fi
