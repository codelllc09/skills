#!/usr/bin/env bash
# 列出/删除隔离残留。用法: cleanup.sh [--list|--rm]
# 约定：临时目录 $PWD/.iso、$ISO_ROOT、${XDG_CACHE_HOME:-$HOME/.cache}/iso*
#       及带 .iso-marker 的 run 目录；容器名 iso-*；VM 快照名 before-*。
# --rm 只删除当前用户拥有且带 .iso-marker 的目录，或 $PWD/.iso / ~/.cache/iso；
#     不删容器/快照/进程，拒绝 /、$HOME、$CACHE、$PWD 及其祖先路径。
set -u

case "${OSTYPE:-}" in
	msys*|cygwin*)
		echo "✗ cleanup.sh 不支持 Windows 原生（Git Bash/MSYS）；Linux 隔离进 WSL 运行" >&2
		exit 2
		;;
esac

RM=0
while [ $# -gt 0 ]; do
	case "$1" in
		--list) shift ;;
		--rm) RM=1; shift ;;
		-h|--help) sed -n '2,4p' "$0"; exit 0 ;;
		*) echo "unknown: $1" >&2; exit 2 ;;
	esac
done

CACHE=${XDG_CACHE_HOME:-$HOME/.cache}
DIRS=()
add_dir() {
	local d=$1 i
	[ -e "$d" ] || [ -L "$d" ] || return 0
	for ((i = 0; i < ${#DIRS[@]}; i++)); do
		[ "${DIRS[$i]}" = "$d" ] && return 0
	done
	DIRS+=("$d")
}

canon() {
	if command -v realpath >/dev/null 2>&1; then
		realpath -m -- "$1" 2>/dev/null || printf '%s' "$1"
	else
		printf '%s' "$1"
	fi
}

is_path_or_ancestor() {
	[ "$1" = "$2" ] && return 0
	case "$2" in "$1"/*) return 0 ;; esac
	return 1
}

scan_markers() {
	local root=$1 depth=$2
	[ -d "$root" ] || return 0
	while IFS= read -r -d '' m; do
		add_dir "$(dirname "$m")"
	done < <(find "$root" -maxdepth "$depth" -type f -name .iso-marker -print0 2>/dev/null)
}

[ -d "$PWD/.iso" ] && add_dir "$PWD/.iso"
[ -n "${ISO_ROOT:-}" ] && [ -d "$ISO_ROOT" ] && add_dir "$ISO_ROOT"
for d in "$CACHE"/iso "$CACHE"/iso-* "$CACHE"/iso.*; do
	[ -d "$d" ] && add_dir "$d"
done
scan_markers "$CACHE" 3
[ -n "${ISO_ROOT:-}" ] && scan_markers "$ISO_ROOT" 2

echo "dirs:"
if [ "${#DIRS[@]}" -eq 0 ]; then
	echo "  none"
else
	for d in "${DIRS[@]}"; do
		n=$(find "$d" -type f 2>/dev/null | wc -l | tr -d ' ')
		echo "  $d (${n} files)"
	done
fi

if [ "$RM" = 1 ]; then
	echo "removed:"
	removed=0
	HOME_C=$(canon "$HOME")
	PWD_C=$(canon "$PWD")
	CACHE_C=$(canon "$CACHE")
	TMP_C=$(canon "${TMPDIR:-/tmp}")
	PWD_ISO_C=$(canon "$PWD/.iso")
	CACHE_ISO_C=$(canon "$CACHE/iso")
	for d in "${DIRS[@]}"; do
		if [ -L "$d" ]; then
			echo "  skip symlink $d"
			continue
		fi
		[ -d "$d" ] || continue
		c=$(canon "$d")
		protected=""
		for p in "$HOME_C" "$PWD_C" "$CACHE_C" "$TMP_C"; do
			if is_path_or_ancestor "$c" "$p"; then
				protected=$p
				break
			fi
		done
		if [ -n "$protected" ]; then
			echo "  skip protected $d ($c)"
			continue
		fi
		if [ ! -O "$c" ]; then
			echo "  skip not-owned $d"
			continue
		fi
		allowed=0
		[ "$c" = "$PWD_ISO_C" ] && allowed=1
		[ "$c" = "$CACHE_ISO_C" ] && allowed=1
		[ -e "$c/.iso-marker" ] && allowed=1
		if [ "$allowed" != 1 ]; then
			echo "  skip unmarked $d"
			continue
		fi
		if rm -rf -- "$c"; then
			echo "  $d"
			removed=1
		fi
	done
	[ "$removed" = 1 ] || echo "  none"
fi

echo "containers:"
found=0
for rt in podman docker; do
	command -v "$rt" >/dev/null 2>&1 || continue
	if [ "$rt" = podman ]; then
		[ -d "${XDG_DATA_HOME:-$HOME/.local/share}/containers/storage" ] || continue
	else
		[ -S /var/run/docker.sock ] || [ -S "${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/docker.sock" ] || continue
	fi
	c=$("$rt" ps -a --format '{{.Names}} {{.Status}} {{.Image}}' 2>/dev/null | grep '^iso-' || true)
	if [ -n "$c" ]; then
		found=1
		printf '%s\n' "$c" | sed 's/^/  /'
	fi
done
[ "$found" = 1 ] || echo "  none"

echo "processes:"
p=$(pgrep -a -f 'Xvfb|weston|bwrap' 2>/dev/null || true)
if [ -n "$p" ]; then printf '%s\n' "$p" | sed 's/^/  /'; else echo "  none"; fi

echo "snapshots:"
found=0
if command -v virsh >/dev/null 2>&1; then
	for vm in $(virsh -c qemu:///session list --all --name 2>/dev/null); do
		s=$(virsh -c qemu:///session snapshot-list --name "$vm" 2>/dev/null | grep '^before-' || true)
		[ -n "$s" ] || continue
		found=1
		printf '%s\n' "$s" | sed "s/^/  $vm /"
	done
fi
[ "$found" = 1 ] || echo "  none"
