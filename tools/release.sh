#!/bin/sh
# Builds the program that is published: once with counters, then, after it has done some usual work, for good, laid out for what
# that work used most. Needs Blood 0.0.22, clang 18 with libclang-rt-18-dev, llvm-profdata, python3, node, git and tmux.
set -eu
cd "$(dirname "$0")/.."
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
export BLOOD_CPU=generic BLOOD_NO_RELR=1
blood build vein.main -o "$work/counting" --pgo generate="$work/counts"
python3 e2e/run.py --vein "$work/counting" --jobs 2
llvm-profdata merge -o "$work/counts.profdata" "$work"/counts/*
blood build vein.main -o ./vein --pgo use="$work/counts.profdata"
python3 e2e/run.py --vein ./vein --jobs 2
