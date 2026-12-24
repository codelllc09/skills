#!/usr/bin/env bash
# L2 bwrap 运行器：封装挂载、只读源码、run 目录与 probe 预检。
# 用法: run-l2.sh [--ro PATH] [--rw PATH] [--share-net] [--no-probe] [--] <command...>
# 默认只读挂载 $PWD；run 目录 ${ISO_ROOT:-$PWD/.iso}/run.<ts>.<pid> 可写并自动跑 probe。
# 工具目录（node/venv 等）用 --ro PATH 追加绑定；需要联网时用 --share-net（报告注明理由）。
set -u

usage() { sed -n '2,5p' "$0"; }

RO_PATHS=()
RW_PATHS=()
SHARE_NET=0
NO_PROBE=0
while [ $# -gt 0 ]; do
	case "$1" in
		--ro)
			[ $# -ge 2 ] || { echo "missing: --ro PATH" >&2; exit 2; }
			RO_PATHS+=("$2")
			shift 2
			;;
		--rw)
			[ $# -ge 2 ] || { echo "missing: --rw PATH" >&2; exit 2; }
			RW_PATHS+=("$2")
			shift 2
			;;
		--share-net) SHARE_NET=1; shift ;;
		--no-probe) NO_PROBE=1; shift ;;
		--) shift; break ;;
		-h|--help) usage; exit 0 ;;
		-*) echo "unknown: $1 (use -- before command)" >&2; exit 2 ;;
		*) break ;;
	esac
done
[ $# -gt 0 ] || { usage >&2; exit 2; }

command -v bwrap >/dev/null 2>&1 || { echo "bwrap unavailable; stop and report" >&2; exit 1; }

abs_path() {
	case "$1" in
		/*) printf '%s' "$1" ;;
		*) printf '%s/%s' "$PWD" "$1" ;;
	esac
}

W=$PWD
ISO_DIR="${ISO_ROOT:-$W/.iso}/run.$(date +%s).$$"
mkdir -p "$ISO_DIR/work" || exit 1
touch "$ISO_DIR/.iso-marker"

SCRIPT_DIR=$(cd "$(dirname "$0")/.." && pwd)
HOST_HOME=$HOME

ARGS=(--die-with-parent --unshare-all --new-session --clearenv
	--ro-bind /usr /usr --ro-bind /etc /etc --ro-bind /sys /sys --proc /proc
	--symlink usr/bin /bin --symlink usr/lib /lib --symlink usr/lib64 /lib64
	--dev /dev)
if [ -e /dev/dri/renderD128 ]; then
	ARGS+=(--dev-bind /dev/dri/renderD128 /dev/dri/renderD128)
fi
ARGS+=(--tmpfs /tmp --ro-bind "$W" "$W" --bind "$ISO_DIR" "$ISO_DIR" --chdir "$W"
	--setenv HOME /tmp --setenv TMPDIR /tmp --setenv PATH "$PATH"
	--setenv TERM "${TERM:-xterm-256color}" --setenv ISO_HOST_HOME "$HOST_HOME")
[ "$SHARE_NET" = 1 ] && ARGS+=(--share-net)

for p in ${RO_PATHS[@]+"${RO_PATHS[@]}"}; do
	p=$(abs_path "$p")
	[ -e "$p" ] || { echo "missing: $p" >&2; exit 2; }
	ARGS+=(--ro-bind "$p" "$p")
done
for p in ${RW_PATHS[@]+"${RW_PATHS[@]}"}; do
	p=$(abs_path "$p")
	mkdir -p "$p" || exit 1
	ARGS+=(--bind "$p" "$p")
done

if [ "$NO_PROBE" = 1 ]; then
	printf 'run_dir=%s\n' "$ISO_DIR" >&2
	exec bwrap "${ARGS[@]}" -- "$@"
fi

case "$SCRIPT_DIR" in
	"$W"|"$W"/*) ;;
	*) ARGS+=(--ro-bind "$SCRIPT_DIR" "$SCRIPT_DIR") ;;
esac

cat > "$ISO_DIR/entry.sh" <<'EOS'
#!/usr/bin/env bash
set -eu
PROBE_ARGS=(--expect L2 --workspace "$ISO_WORKSPACE")
[ "${ISO_ALLOW_NET:-0}" = 1 ] && PROBE_ARGS+=(--allow-net)
bash "$ISO_SCRIPT_DIR/scripts/probe.sh" "${PROBE_ARGS[@]}"
if [ "$#" -gt 0 ]; then exec "$@"; fi
EOS

printf 'run_dir=%s\n' "$ISO_DIR" >&2
exec bwrap "${ARGS[@]}" \
	--setenv ISO_SCRIPT_DIR "$SCRIPT_DIR" --setenv ISO_WORKSPACE "$W" --setenv ISO_ALLOW_NET "$SHARE_NET" \
	-- /bin/bash "$ISO_DIR/entry.sh" "$@"
