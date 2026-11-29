#!/usr/bin/env bash
# 列出隔离残留：只读，不删除。用法: cleanup.sh [--list]
# 约定：L3 容器名 iso-*；L4 快照名 before-*；L1 目录 $PWD/.iso 或 ~/.cache/iso-*。
set -u

while [ $# -gt 0 ]; do
	case "$1" in
		--list|-h|--help) shift ;;
		*) echo "unknown: $1" >&2; exit 2 ;;
	esac
done

show() {
	out=$("$@" 2>/dev/null)
	if [ -n "$out" ]; then printf '%s\n' "$out" | sed 's/^/  /'; else echo "  none"; fi
}

echo "dirs:"
found=0
for d in "$PWD/.iso" "${XDG_CACHE_HOME:-$HOME/.cache}"/iso-* /tmp/iso-*; do
	[ -e "$d" ] || continue
	found=1
	n=$(find "$d" -type f 2>/dev/null | wc -l | tr -d ' ')
	echo "  $d (${n} files)"
done
[ "$found" = 1 ] || echo "  none"

echo "containers:"
if command -v podman >/dev/null 2>&1; then
	c=$(podman ps -a --format '{{.Names}} {{.Status}} {{.Image}}' 2>/dev/null | grep '^iso-' || true)
	if [ -n "$c" ]; then printf '%s\n' "$c" | sed 's/^/  /'; else echo "  none"; fi
else
	echo "  none (no podman)"
fi

echo "processes:"
p=$(pgrep -a -f 'Xvfb|weston' 2>/dev/null || true)
if [ -n "$p" ]; then printf '%s\n' "$p" | sed 's/^/  /'; else echo "  none"; fi

echo "snapshots:"
if command -v virsh >/dev/null 2>&1; then
	found=0
	for vm in $(virsh -c qemu:///session list --name 2>/dev/null); do
		s=$(virsh -c qemu:///session snapshot-list --name "$vm" 2>/dev/null | grep '^before-' || true)
		[ -n "$s" ] || continue
		found=1
		printf '%s\n' "$s" | sed "s/^/  $vm /"
	done
	[ "$found" = 1 ] || echo "  none"
else
	echo "  none (no virsh)"
fi
