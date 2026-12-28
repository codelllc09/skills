#!/bin/bash
# Usage: check-deps.sh [--tier L1|L2|L3|L4] [--network isolated|host]
#   [--display x11|wayland|nested] [--connect [--backend podman|docker]]
# L2 tests a disposable namespace. L3/L4 only inventory binaries unless --connect.
set -uo pipefail
PATH=/usr/bin:/bin
tier= network= display= backend= connect=0
usage_error() { echo "invalid or missing value: $1" >&2; exit 2; }
while (($#)); do
	case "$1" in
		--tier|--network|--display|--backend)
			[[ -n ${2:-} && $2 != -* ]] || usage_error "$1"
			case $1 in
				--tier) [[ -z $tier ]] || usage_error "$1"; tier=$2 ;;
				--network) [[ -z $network ]] || usage_error "$1"; network=$2 ;;
				--display) [[ -z $display ]] || usage_error "$1"; display=$2 ;;
				--backend) [[ -z $backend ]] || usage_error "$1"; backend=$2 ;;
			esac
			shift 2 ;;
		--connect) connect=1; shift ;;
		--help|-h) sed -n '2,4p' "$0"; exit 0 ;;
		*) usage_error "$1" ;;
	esac
done
case $tier in ""|L1|L2|L3|L4) ;; *) usage_error --tier ;; esac
case $network in "") ;; isolated|host) [[ $tier == L2 ]] || usage_error --network ;; *) usage_error --network ;; esac
case $display in "") ;; x11|wayland|nested) [[ $tier == L2 && $network != host ]] || usage_error --display ;; *) usage_error --display ;; esac
if ((connect)) && [[ $tier != L3 && $tier != L4 ]]; then usage_error --connect; fi
if ((connect)) && [[ $tier == L3 ]]; then
	[[ $backend == podman || $backend == docker ]] || usage_error --backend
elif [[ -n $backend ]]; then usage_error --backend; fi
case "$(uname -s)" in
	Linux) platform=linux
		if [[ -n ${WSL_DISTRO_NAME:-} ]] || grep -qi microsoft /proc/version; then platform=wsl; fi ;;
	MSYS*|MINGW*|CYGWIN*) platform=windows ;;
	*) platform=unsupported ;;
esac
echo "platform=$platform"
need() { command -v "$1" >/dev/null; }
runtime() {
	local backend=$1
	shift
	if ! need "$backend"; then echo missing
	elif ((!connect)); then echo installed
	elif ! need timeout; then echo unknown:no-timeout
	elif timeout -k 1 5 "$backend" "$@" >/dev/null 2>&1; then echo connected
	else echo unavailable; fi
}
check_linux() {
	local t=$1 c err
	local -a tools=(bash python3 stat realpath) net=()
	if [[ $t == L2 ]]; then
		tools+=(bwrap timeout)
		case "$display" in
			x11) tools+=(dbus-run-session Xvfb xauth xdpyinfo) ;;
			wayland) tools+=(dbus-run-session weston) ;;
			nested) tools+=(dbus-run-session Xvfb xauth xdpyinfo weston) ;;
		esac
	fi
	for c in "${tools[@]}"; do need "$c" || { echo "missing:$c"; return; }; done
	python3 -IB -c 'import sys; sys.exit(sys.version_info < (3, 9))' || { echo "missing:python3.9+"; return; }
	if [[ $t == L2 ]]; then
		if [[ $network == host ]]; then net+=(--share-net); fi
		[[ -x /usr/bin/bwrap ]] || { echo missing:/usr/bin/bwrap; return; }
		err=$(timeout -k 1 5 /usr/bin/bwrap --die-with-parent --unshare-all "${net[@]}" --new-session --clearenv \
			--ro-bind /usr /usr --symlink usr/bin /bin --symlink usr/lib /lib --symlink usr/lib64 /lib64 \
			--ro-bind-fd 3 /__iso-read --file 0 /__iso-live --lock-file /__iso-live --size 65536 --tmpfs /tmp \
			--json-status-fd 1 --proc /proc --dev /dev -- /bin/true 3</usr/bin/true </dev/null 2>&1 >/dev/null) || {
			case "$err" in
				*NETLINK_ROUTE*) echo unusable:network-namespace ;;
				*'Unknown option'*) echo unusable:bwrap-options ;;
				*'namespace'*) echo unusable:namespaces ;;
				*) echo unusable:bwrap-start ;;
			esac
			return
		}
	fi
	echo ok
}
for t in L1 L2 L3 L4; do
	[[ -z $tier || $t == "$tier" ]] || continue
	if [[ $platform == windows ]]; then value=unsupported:windows-native
	elif [[ $platform == unsupported ]]; then value=unsupported:platform
	else
		case "$t" in
			L1|L2) value=$(check_linux "$t") ;;
			L3)
				podman=unselected docker=unselected
				if [[ $backend != docker ]]; then
					podman=$(unset CONTAINER_HOST CONTAINER_CONNECTION; runtime podman --remote=false info)
					echo "podman=$podman"
				fi
				if [[ $backend != podman ]]; then
					docker=$(unset DOCKER_HOST DOCKER_CONTEXT DOCKER_TLS_VERIFY DOCKER_CERT_PATH
						runtime docker --host unix:///var/run/docker.sock system info)
					echo "docker=$docker"
				fi
				value=unavailable
				for candidate in "$podman" "$docker"; do
					case "$candidate" in installed|connected) value="ok:$candidate"; break ;; esac
				done ;;
			L4)
				value=$(runtime virsh --readonly -c qemu:///session list --all)
				case "$value" in installed|connected) value="ok:$value" ;; esac ;;
		esac
	fi
	echo "$t=$value"
done
[[ -z $tier || $value == ok* ]]
