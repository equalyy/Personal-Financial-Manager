#!/bin/sh
set -eu
cd "$(dirname "$0")"

if [ ! -x .venv/bin/python ] || ! .venv/bin/python -c 'import sys; assert sys.version_info >= (3, 12)' 2>/dev/null; then
    if ! python3 -c 'import sys; assert sys.version_info >= (3, 12)' 2>/dev/null; then
        printf '%s\n' 'Install Python 3.12+ from https://www.python.org/downloads/macos/ and run this file again.' >&2
        exit 1
    fi
    python3 -m venv .venv
fi
if ! .venv/bin/python -m pip --version >/dev/null 2>&1; then
    .venv/bin/python -m ensurepip --upgrade
fi
.venv/bin/python -m pip --disable-pip-version-check install -r requirements.txt
.venv/bin/python -m pip --disable-pip-version-check check
exec .venv/bin/python run.py "$@"
