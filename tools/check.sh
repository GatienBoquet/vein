#!/bin/sh
# The quick checks. GitHub runs them for every pull request; tools/ready.sh runs the tests as well.
set -eu
cd "$(dirname "$0")/.."

blood check

# The scripts that people run have to be ones that a shell and Python can read.
for f in install.sh tools/*.sh; do sh -n "$f"; done
python3 -m compileall -q e2e bench tools

# Nothing the linter says is left as it is.
python3 tools/lint.py
