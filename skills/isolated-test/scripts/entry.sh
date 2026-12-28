#!/usr/bin/env bash
# Keep target output off the control channel. No target until the parent agrees.
set -eu
scripts=$1 tier=$2 network=$3 display=$4 target_path=$5
shift 5
/bin/bash "$scripts/probe.sh" --expect "$tier" --workspace "$PWD" --network "$network"
IFS= read -r gate && [[ $gate == start ]] || exit 125
unset ISO_PARENT_WORKSPACE ISO_PARENT_HOME ISO_PARENT_MNT ISO_PARENT_PID ISO_PARENT_IPC ISO_PARENT_NET ISO_PROXY ISO_BACKEND
if [[ $tier == L2 ]]; then
	export ISO_WORKSPACE=$PWD ISO_ALLOW_NET=0
	if [[ $network == host ]]; then export ISO_ALLOW_NET=1; fi
fi
if [[ $display != none ]]; then
	[[ $tier == L2 && $network == isolated ]] || exit 125
	exec dbus-run-session -- /bin/bash "$scripts/display.sh" "$display" "$target_path" "$@" 3>&1 >&2
fi
export PATH=$target_path
exec >&2
exec -- "$@"
