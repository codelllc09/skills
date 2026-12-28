#!/usr/bin/env bash
# Internal only. Start servers after the runner verified the private namespaces.
set -euo pipefail
mode=$1 target_path=$2
shift 2
rt=$XDG_RUNTIME_DIR
[[ $rt == /run/iso/runtime && -O $rt && ! -L $rt && $DBUS_SESSION_BUS_ADDRESS == unix:* &&
   -z ${DISPLAY:-} && -z ${WAYLAND_DISPLAY:-} && -z ${XAUTHORITY:-} && -f /__iso/entry.sh ]] || exit 125
xpid= wpid=
stop_servers() {
	local pid
	for pid in "$wpid" "$xpid"; do
		[[ -n $pid ]] || continue
		kill -TERM "$pid" 2>/dev/null || :
		wait "$pid" 2>/dev/null || :
	done
}
trap stop_servers EXIT
trap 'exit 143' TERM INT HUP
umask 077

start_x() {
	local display cookie reason status
	export XAUTHORITY=$rt/Xauthority
	: > "$XAUTHORITY"
	cookie=$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')
	[[ ${#cookie} == 32 ]]
	printf 'add :0 . %s\n' "$cookie" | xauth -q >&2
	Xvfb -displayfd 3 -auth "$XAUTHORITY" -nolisten tcp -noreset -screen 0 1024x640x24 \
		3>"$rt/display" </dev/null >"$rt/xvfb.log" 2>&1 &
	xpid=$!
	until [[ -s $rt/display ]] && IFS= read -r display < "$rt/display"; do
		kill -0 "$xpid" || { tail -8 "$rt/xvfb.log" >&2; return 1; }
		sleep 0.04
	done
	[[ $display =~ ^[0-9]+$ && -S /tmp/.X11-unix/X$display ]]
	export DISPLAY=:$display
	printf 'add %s . %s\n' "$DISPLAY" "$cookie" | xauth -q >&2
	timeout 2 xdpyinfo >/dev/null
	status=0
	reason=$(XAUTHORITY=/dev/null timeout 2 xdpyinfo 2>&1 >/dev/null) || status=$?
	if [[ $status != 1 || $reason != *"Authorization required"* ]]; then
		echo 'cannot confirm X11 authentication rejection' >&2
		exit 125
	fi
	timeout 2 xdpyinfo >/dev/null
}

start_wayland() {
	local backend=$1
	weston -B "$backend" --renderer=pixman --socket=wayland-iso --shell=kiosk-shell.so \
		--width=1024 --height=640 --idle-time=0 --no-config --log="$rt/weston.log" 3>&- </dev/null >&2 &
	wpid=$!
	export WAYLAND_DISPLAY=wayland-iso
	until [[ -S $rt/$WAYLAND_DISPLAY && -O $rt/$WAYLAND_DISPLAY ]]; do
		kill -0 "$wpid" 2>/dev/null || { tail -12 "$rt/weston.log" >&2; return 1; }
		sleep 0.04
	done
	wayland_ready
}

wayland_ready() {
	[[ -S $rt/$WAYLAND_DISPLAY && -O $rt/$WAYLAND_DISPLAY ]] || return 1
	timeout -k 1 3 python3 -IB - <<'PY'
import ctypes as c
lib = c.CDLL("libwayland-client.so.0")
lib.wl_display_connect.restype = c.c_void_p
d = c.c_void_p(lib.wl_display_connect(None))
if not d or lib.wl_display_roundtrip(d) < 0:
    raise SystemExit("Wayland roundtrip failed")
lib.wl_display_disconnect(d)
PY
}

case "$mode" in
	x11) start_x; export GDK_BACKEND=x11 QT_QPA_PLATFORM=xcb ;;
	wayland) start_wayland headless ;;
	nested)
		start_x
		start_wayland x11
		export ISO_X_DISPLAY=$DISPLAY ISO_X_AUTHORITY=$XAUTHORITY
		unset DISPLAY XAUTHORITY ;;
	*) exit 125 ;;
esac
if [[ $mode != x11 ]]; then export GDK_BACKEND=wayland QT_QPA_PLATFORM=wayland; fi
export XDG_SESSION_TYPE=$GDK_BACKEND ISO_DISPLAY_MODE=$mode
printf 'display_ready=%s\n' "$mode" >&3
IFS= read -r gate && [[ $gate == start ]] || exit 125
alive() {
	local pid
	for pid in "$wpid" "$xpid"; do
		[[ -z $pid ]] || kill -0 "$pid" 2>/dev/null || return 1
	done
	if [[ -n $xpid ]]; then
		local name=${DISPLAY:-${ISO_X_DISPLAY:-}} auth=${XAUTHORITY:-${ISO_X_AUTHORITY:-}}
		[[ -S /tmp/.X11-unix/X${name#:} ]] || return 1
		DISPLAY=$name XAUTHORITY=$auth timeout -k 1 2 xdpyinfo >/dev/null || return 1
	fi
	if [[ -n $wpid ]]; then wayland_ready || return 1; fi
}
alive || exit 125
rc=0
( export PATH=$target_path; exec -- "$@" ) 3>&- || rc=$?
printf 'test_exit=%s\n' "$rc" >&3
if ! alive; then
	echo 'display_alive=no' >&3
	exit 125
fi
echo 'display_alive=yes' >&3
exit "$rc"
