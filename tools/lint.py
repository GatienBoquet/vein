#!/usr/bin/env python3
"""Runs Blood's linter and fails for anything it says about code of this repository.

Packages that come from elsewhere, such as `http` and `tui`, are linted along with it; what is said about those is left to them.
"""

import json
import subprocess
import sys

OURS = ("vein.", "script.", "js.", "base.", "web.", "html.", "unorm.")

found = {}
for target in [], ["script"]:
    run = subprocess.run(["blood", "--json", "lint", *target], capture_output=True, text=True)
    try:
        findings = json.loads(run.stdout)["findings"]
    except (ValueError, KeyError):
        sys.exit(f"blood lint gave no list:\n{run.stdout[-2000:]}{run.stderr[-2000:]}")
    for f in findings:
        if f["def_name"].startswith(OURS):
            span = f.get("span") or {}
            where = f"{span['file']}:{span['line']}" if span else f["def_name"]
            found[where, f["rule"]] = f"{where}: {f['rule']}: {f['message']}\n    {f.get('suggestion') or ''}"

for line in sorted(found.values()):
    print(line)
print(f"{len(found)} findings")
sys.exit(1 if found else 0)
