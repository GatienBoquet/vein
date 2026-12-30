#!/bin/sh
# What every pull request has to keep, beside the tests.
set -eu
cd "$(dirname "$0")/.."

# The scripts that people run have to be ones that a shell and Python can read.
for f in install.sh tools/*.sh; do sh -n "$f"; done
python3 -m compileall -q e2e bench
