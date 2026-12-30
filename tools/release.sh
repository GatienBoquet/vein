#!/bin/sh
# Builds the program that is published: once with counters, then, after it has done some usual work, for good, laid out for what
# that work used most. Needs Blood 0.0.28, clang 18 with libclang-rt-18-dev, llvm-profdata, python3, node, git and tmux.
set -eu
cd "$(dirname "$0")/.."
work=$(mktemp -d)
candidate=
trap 'rm -rf "$work"; if [ -n "$candidate" ]; then rm -rf "$candidate"; fi' EXIT
export BLOOD_CPU=generic BLOOD_NO_RELR=1
blood build vein.main -o "$work/counting" --pgo generate="$work/counts"
# One test at a time: two of these that end at the same moment get in each other's way when they write their counts.
python3 e2e/run.py --vein "$work/counting" --jobs 1
llvm-profdata merge -o "$work/counts.profdata" "$work"/counts/*
candidate=$(mktemp -d ./.release.XXXXXXXX)
blood build vein.main -o "$candidate/vein" --pgo use="$work/counts.profdata"
python3 e2e/run.py --vein "$candidate/vein" --jobs 2
mv -T "$candidate/vein" ./vein
