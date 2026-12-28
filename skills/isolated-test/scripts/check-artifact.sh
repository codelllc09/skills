#!/bin/bash
# Usage: check-artifact.sh FILE BYTES SHA256 [WIDTHxHEIGHT [--nonuniform]]
# Compare a finished transfer with the sender's receipt, inside the test boundary.
set -euo pipefail
PATH=/usr/bin:/bin
bad() { echo "artifact: $1" >&2; exit 1; }
if (( $# < 3 || $# > 5 )) || [[ ! $2 =~ ^[1-9][0-9]*$ || ! $3 =~ ^[[:xdigit:]]{64}$ ||
    ( $# -ge 4 && ! ${4:-} =~ ^[1-9][0-9]*x[1-9][0-9]*$ ) || ( $# == 5 && ${5:-} != --nonuniform ) ]]; then
	sed -n '2p' "$0" >&2
	exit 2
fi
[[ -f $1 && ! -L $1 ]] || bad 'expected a regular file'
physical=$(realpath -es -- "$1") || bad 'invalid path'
[[ $(realpath -e -- "$1") == "$physical" ]] || bad 'symlink in path'
exec 3< "$1"
file=/proc/$$/fd/3
stamp=$(stat -Lc '%s:%y:%z' "$file")
[[ ${stamp%%:*} == "$2" ]] || bad 'length mismatch'
hash=$(sha256sum < "$file")
[[ ${hash%% *} == "${3,,}" ]] || bad 'digest mismatch'
if (( $# >= 4 )); then
	command -v magick >/dev/null || bad 'PNG validation requires ImageMagick 7'
	facts=$(timeout -k 1 10 magick -regard-warnings -limit memory 128MiB -limit map 128MiB \
		-limit disk 0 -limit thread 1 png:- -format '%wx%h %k' info: < "$file") || bad 'PNG decode failed'
	read -r size colors <<< "$facts"
	[[ $size == "$4" && $colors =~ ^[0-9]+$ ]] || bad 'unexpected image geometry'
	[[ $# != 5 || $colors -gt 1 ]] || bad 'unexpected uniform image'
fi
[[ ! -L $1 && $1 -ef $file && $(realpath -e -- "$1") == "$physical" &&
   $(stat -Lc '%s:%y:%z' "$file") == "$stamp" ]] || bad 'file changed'
echo 'artifact=verified'
