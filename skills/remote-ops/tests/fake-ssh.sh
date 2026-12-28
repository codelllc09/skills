#!/bin/sh
exec "${REMOTE_TEST_PYTHON:-python3}" "$(dirname "$0")/fake_ssh.py" "$@"
