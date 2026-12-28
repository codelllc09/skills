#!/bin/bash
# Usage: probe.sh [--expect L1|L2|L3|L4] [--workspace DIR] [--from FILE]
#   [--network isolated|private|host] [--require-nested] [--guest-id UUID]
# Only the trusted launcher supplies ISO_PARENT_* before starting the target.
set -uo pipefail
PATH=/usr/bin:/bin

usage() { sed -n '2,4p' "$0"; }
invalid() { echo "invalid or missing argument: $1" >&2; exit 2; }
tier= net= from= workspace= guest= nested=0
while (($#)); do
	case "$1" in
		--expect|--workspace|--from|--guest-id|--network)
			[[ -n ${2:-} && $2 != -* ]] || invalid "$1"
			case "$1" in
				--expect) [[ -z $tier ]] || invalid "$1"; tier=$2 ;;
				--workspace) [[ -z $workspace ]] || invalid "$1"; workspace=$2 ;;
				--from) [[ -z $from ]] || invalid "$1"; from=$2 ;;
				--guest-id) [[ -z $guest ]] || invalid "$1"; guest=${2,,} ;;
				--network) [[ -z $net ]] || invalid "$1"; net=$2 ;;
			esac
			shift 2 ;;
		--allow-net) [[ -z $net ]] || invalid "$1"; net=host; shift ;;
		--require-nested) nested=1; shift ;;
		--help|-h) usage; exit 0 ;;
		*) invalid "$1" ;;
	esac
done
case "$tier" in ""|L1|L2|L3|L4) ;; *) invalid --expect ;; esac
case "$net" in ""|isolated|private|host) ;; *) invalid --network ;; esac
[[ -z $guest || $tier == L4 ]] || invalid --guest-id
[[ $nested == 0 || $tier == L3 ]] || invalid --require-nested
case "$tier" in
	L1) net=${net:-host} ;;
	L2|L3) net=${net:-isolated} ;;
	*) net=${net:-unspecified} ;;
esac

declare -A data=()
fields=(platform env kernel_release pid1 rootfs home home_entries home_writable home_private
	workspace workspace_ro workspace_identity env_clean mount_ns pid_ns ipc_ns net_ns loopback_only egress bwrap socat rg nested)
source=live

# Compare the actual namespaces with the parent, even on a host with no Internet.
namespace() {
	local id
	[[ $2 =~ ^[0-9]+$ ]] && id=$(stat -Lc %i "/proc/self/ns/$1" 2>/dev/null) || { echo unknown; return; }
	if [[ $id == "$2" ]]; then echo same; else echo different; fi
}
loopback_only() {
	local dev line found=no
	[[ -r /proc/net/dev && -r /proc/net/route ]] || { echo unknown; return; }
	while IFS=: read -r dev line; do
		[[ -n $line ]] || continue
		[[ ${dev//[[:space:]]/} == lo ]] || { echo no; return; }
		found=yes
	done < /proc/net/dev
	[[ $found == yes ]] || { echo unknown; return; }
	while read -r dev line; do
		[[ $dev == Iface || $dev == lo ]] || { echo no; return; }
	done < /proc/net/route
	if [[ -e /proc/net/ipv6_route ]]; then
		[[ -r /proc/net/ipv6_route ]] || { echo unknown; return; }
		while read -r line; do
			[[ ${line##* } == lo ]] || { echo no; return; }
		done < /proc/net/ipv6_route
	fi
	echo yes
}
readonly_tree() {
	local p m opts rest seen=no
	p=$(realpath -e -- "$1") || return 1
	[[ $p != / && $p != *$'\n'* && $p != *$'\t'* ]] || return 1
	p=${p//\\/\\134}
	p=${p// /\\040}
	while read -r _ _ _ _ m opts rest; do
		[[ $m == "$p" || $m == "$p/"* ]] || continue
		[[ ,$opts, == *,ro,* ]] || return 1
		if [[ $m == "$p" ]]; then seen=yes; fi
	done < /proc/self/mountinfo
	[[ $seen == yes ]]
}
clean_env() {
	local k
	while IFS= read -r k; do
		case "$k" in
			HOME|PATH|TERM|LANG|PWD|OLDPWD|SHLVL|_|TMPDIR|XDG_CONFIG_HOME|XDG_DATA_HOME|XDG_STATE_HOME|XDG_CACHE_HOME|XDG_RUNTIME_DIR) ;;
			ISO_OUT|ISO_PARENT_WORKSPACE|ISO_PARENT_HOME|ISO_PARENT_MNT|ISO_PARENT_PID|ISO_PARENT_IPC|ISO_PARENT_NET|ISO_PROXY|ISO_BACKEND) ;;
			HTTP_PROXY|http_proxy|HTTPS_PROXY|https_proxy|ALL_PROXY|all_proxy|NO_PROXY|no_proxy)
				[[ $net == host && ${ISO_PROXY:-} == inherited ]] || return 1 ;;
			*) return 1 ;;
		esac
	done < <(compgen -e)
}
private_home() {
	local id dir
	[[ -n ${HOME:-} && -d $HOME && -O $HOME && ! -L $HOME && -w $HOME ]] || return 1
	id=$(stat -Lc '%d:%i' -- "$HOME") || return 1
	[[ ${ISO_PARENT_HOME:-} =~ ^[0-9]+:[0-9]+$ && $id != "$ISO_PARENT_HOME" ]] || return 1
	[[ $(stat -Lc %a -- "$HOME") == 700 && $HOME != "${TMPDIR:-}" ]] || return 1
	for dir in "${TMPDIR:-}" "${XDG_RUNTIME_DIR:-}" "${XDG_CONFIG_HOME:-}" "${XDG_DATA_HOME:-}" "${XDG_STATE_HOME:-}" "${XDG_CACHE_HOME:-}"; do
		[[ -d $dir && ! -L $dir && -w $dir && -O $dir && $dir != "$HOME" ]] || return 1
	done
	[[ $(stat -Lc %a -- "$XDG_RUNTIME_DIR") == 700 ]]
}
nested_ok() {
	local tool
	for tool in bwrap socat rg timeout; do command -v "$tool" >/dev/null || return 1; done
	timeout -k 1 4 bwrap --die-with-parent --new-session --unshare-all --clearenv \
		--ro-bind /usr /usr --symlink usr/bin /bin --symlink usr/lib /lib \
		--symlink usr/lib64 /lib64 --proc /proc --dev /dev -- /bin/true >/dev/null 2>&1
}

if [[ -n $from ]]; then
	[[ -f $from && -r $from ]] || invalid --from
	source=replay
	while IFS= read -r line || [[ -n $line ]]; do
		line=${line%$'\r'}
		[[ $line == *=* ]] || continue
		key=${line%%=*}
		[[ $key =~ ^[a-z0-9_]+$ ]] || continue
		case " ${fields[*]} host_home guest_id " in
			*" $key "*)
				[[ ! -v 'data[$key]' ]] || invalid "duplicate $key"
				data[$key]=${line#*=} ;;
		esac
	done < "$from"
else
	[[ $(uname -s) == Linux ]] || { echo "Linux or WSL required; Windows uses probe.ps1" >&2; exit 2; }
	data[platform]=linux
	data[kernel_release]=$(uname -r)
	if [[ ${data[kernel_release],,} == *microsoft* || -n ${WSL_DISTRO_NAME:-} ]]; then data[platform]=wsl; fi
	data[pid1]=$(cat /proc/1/comm 2>/dev/null || echo unknown)
	data[rootfs]=$(stat -fc %T / 2>/dev/null || echo unknown)
	data[env]=host
	if [[ ${ISO_BACKEND:-} == bwrap || ${data[pid1]} == bwrap ]]; then
		data[env]=bwrap
	elif [[ -e /run/.containerenv || -e /.dockerenv ]] || grep -qE 'docker|podman|libpod' /proc/1/cgroup 2>/dev/null; then
		data[env]=container
	elif [[ ${data[platform]} == wsl ]]; then
		data[env]=wsl
	elif [[ -z $tier || $tier == L4 ]]; then
		if timeout 2 systemd-detect-virt --container --quiet 2>/dev/null; then
			data[env]=container
		elif timeout 2 systemd-detect-virt --vm --quiet 2>/dev/null ||
			grep -qiE 'QEMU|KVM|VirtualBox|VMware' /sys/class/dmi/id/product_name 2>/dev/null; then
			data[env]=vm
		fi
	fi
	if [[ $tier == L4 && -r /sys/class/dmi/id/product_uuid ]]; then
		IFS= read -r 'data[guest_id]' < /sys/class/dmi/id/product_uuid || :
	fi
	data[home]=missing
	data[home_writable]=no
	if [[ -n ${HOME:-} && -d $HOME ]]; then
		data[home]=present
		if [[ -w $HOME ]]; then data[home_writable]=yes; fi
		if [[ $tier == L1 || $tier == L2 ]]; then
			data[home_entries]=$(find "$HOME" -mindepth 1 -maxdepth 1 -printf . 2>/dev/null | wc -c) || data[home_entries]=unknown
		fi
	fi
	if private_home; then data[home_private]=yes; else data[home_private]=no; fi
	if clean_env; then data[env_clean]=yes; else data[env_clean]=no; fi
	dir=${workspace:-/workspace}
	data[workspace]=absent
	if [[ -d $dir ]]; then
		data[workspace]=present
		if [[ $(stat -Lc "%d:%i" -- "$dir") == "${ISO_PARENT_WORKSPACE:-missing}" ]]; then
			data[workspace_identity]=same
		fi
		if readonly_tree "$dir"; then data[workspace_ro]=yes; else data[workspace_ro]=no; fi
	fi
	data[mount_ns]=$(namespace mnt "${ISO_PARENT_MNT:-}")
	data[pid_ns]=$(namespace pid "${ISO_PARENT_PID:-}")
	data[ipc_ns]=$(namespace ipc "${ISO_PARENT_IPC:-}")
	data[net_ns]=$(namespace net "${ISO_PARENT_NET:-}")
	data[loopback_only]=$(loopback_only)
	data[egress]=unknown
	if [[ ${data[net_ns]} == different && ${data[loopback_only]} == yes ]]; then data[egress]=blocked; fi
	for tool in bwrap socat rg; do
		if command -v "$tool" >/dev/null; then data[$tool]=present; else data[$tool]=absent; fi
	done
	if ((nested)); then
		if nested_ok; then data[nested]=verified; else data[nested]=failed; fi
	fi
fi

# Preserve the failed fact when personal paths are removed from a saved report.
if [[ -n ${data[host_home]:-} && ${data[home]:-} == "${data[host_home]}" ]]; then
	data[home_private]=no
fi
printf 'source=%s\nnetwork=%s\n' "$source" "$net"
for key in "${fields[@]}"; do
	v=${data[$key]:-unknown}
	# Saved probes may contain user paths. Do not relay them.
	if [[ $key == home && $v == /* ]]; then v=present; fi
	[[ $v =~ ^[A-Za-z0-9._+-]+$ ]] || v=redacted
	printf '%s=%s\n' "$key" "$v"
done
[[ -n $tier ]] || exit 0

fail=0
bad() { printf 'assert: %s FAIL\n' "$1"; fail=1; }
require() { [[ ${data[$1]:-} == "$2" ]] || bad "$1=$2"; }
case "${data[platform]:-}" in linux|wsl) ;; *) bad platform ;; esac
if [[ -n $workspace || $tier == L2 || $tier == L3 ]]; then require workspace present; fi
if [[ $tier == L1 || $tier == L2 ]]; then
	case "${data[home]:-}" in present|/?*) ;; *) bad home ;; esac
	[[ ${data[home]:-} != "${data[host_home]:-}" ]] || bad "home differs from host"
	require home_writable yes
	require home_private yes
	require env_clean yes
fi
case "$tier" in
	L1)
		[[ $net == host ]] || bad "L1 shares host network"
		require net_ns same ;;
	L2)
		require env bwrap
		require workspace_identity same
		require mount_ns different
		require ipc_ns different
		require pid_ns different
		require workspace_ro yes ;;
	L3)
		require env container
		require workspace_identity same
		require mount_ns different
		require pid_ns different
		require ipc_ns different
		require workspace_ro yes
		if ((nested)); then
			require bwrap present; require socat present; require rg present
			require nested verified
		fi ;;
	L4)
		require platform linux
		require env vm
		observed=${data[guest_id]:-}
		if [[ ! $guest =~ ^[[:xdigit:]]{8}(-[[:xdigit:]]{4}){3}-[[:xdigit:]]{12}$ ||
			$guest == 00000000-0000-0000-0000-000000000000 ||
			$guest == ffffffff-ffff-ffff-ffff-ffffffffffff || ${observed,,} != "$guest" ]]; then
			bad "guest identity unverified"
		fi
		case "$net" in
			isolated) require loopback_only yes ;;
			unspecified) ;;
			*) bad "verify VM network outside the guest" ;;
		esac ;;
esac
if [[ $tier == L2 || $tier == L3 ]]; then
	case "$net" in
		isolated) require net_ns different; require loopback_only yes; require egress blocked ;;
		host) require net_ns same; [[ ${data[egress]:-} != blocked ]] || bad "shared network mislabeled" ;;
		private) require net_ns different; require loopback_only no; [[ ${data[egress]:-} != blocked ]] || bad "verify private network policy" ;;
	esac
fi
if ((fail)); then echo "RESULT=FAIL tier=$tier"; exit 1; fi
echo "RESULT=PASS tier=$tier"
