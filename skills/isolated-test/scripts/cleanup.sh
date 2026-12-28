#!/bin/bash
set -eu
case "${OSTYPE:-}" in
	msys*|cygwin*|darwin*) echo "Linux or WSL required" >&2; exit 2 ;;
esac
base=$(CDPATH= cd -- "$(/usr/bin/dirname -- "$0")" && pwd -P)
exec /usr/bin/python3 -IBS "$base/run_store.py" "$@"
