#!/bin/sh
# Everything that has to pass before a pull request is opened or changed: the quick checks, all tests, and the program itself
# against a scripted model. About four minutes. Needs Blood 0.0.30, python3, node, git and tmux.
set -eu
cd "$(dirname "$0")/.."

tools/check.sh
blood test
blood test script
BLOOD_CPU=generic BLOOD_NO_RELR=1 blood build vein.main -o ./vein
python3 e2e/run.py --vein ./vein --jobs 2
echo "Ready."
