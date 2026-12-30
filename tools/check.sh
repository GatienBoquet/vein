#!/bin/sh
# The quick checks. GitHub runs them for every pull request; tools/ready.sh runs the tests as well.
set -eu
cd "$(dirname "$0")/.."

# A file that needs more lines than this holds more than one thing.
long=$(git ls-files -co --exclude-standard -- '*.blood' '*.py' '*.mjs' '*.js' '*.sh' '*.md' | while read -r f; do
    if [ -f "$f" ]; then n=$(wc -l < "$f"); if [ "$n" -gt 1000 ]; then echo "$f has $n lines"; fi; fi
done)
if [ -n "$long" ]; then
    echo "$long"
    echo "No file may have more than 1000 lines: split it by what its parts are for."
    exit 1
fi

blood check
# Nothing the linter says is left as it is.
python3 tools/lint.py

# The scripts that people run have to be ones that a shell and Python can read.
for f in install.sh tools/*.sh; do sh -n "$f"; done
python3 -m compileall -q e2e bench tools
