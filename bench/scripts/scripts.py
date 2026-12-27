#!/usr/bin/env python3
"""What the model does with codemode on a few jobs, with and without it, three times each. Writes rapport-scripts.txt."""
import json, os, shutil, subprocess, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
WORK = Path.home() / ".cache" / "vein-scripts"
VEIN = WORK / "vein"
shutil.rmtree(WORK, ignore_errors=True); WORK.mkdir(parents=True)
shutil.copy2(HERE / "vein-linux-x86_64", VEIN); VEIN.chmod(0o755)
REPORT, lines = HERE / "rapport-scripts.txt", []
def out(t=""):
    print(t, flush=True); lines.append(t); REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")

def rename(d):
    (d / "src").mkdir()
    for i in range(30):
        (d / "src" / f"mod{i}.py").write_text(f"def area_{i}(w, h):\n    # old name {i}\n    return w * h + {i}\n\n\ndef twice_{i}(w, h):\n    return 2 * area_{i}(w, h)\n")
    test = "import unittest, importlib, sys\nsys.path.insert(0, 'src')\nclass T(unittest.TestCase):\n    def test(self):\n        for i in range(30):\n            m = importlib.import_module(f'mod{i}')\n            f = getattr(m, f'surface_{i}')\n            self.assertEqual(f(2, 3), 6 + i)\n            self.assertEqual(f.__doc__, f'Surface {i}.')\n            self.assertEqual(getattr(m, f'twice_{i}')(2, 3), 12 + 2 * i)\n"
    (d / "test_all.py").write_text(test)
    def check():
        (d / "test_all.py").write_text(test)
        return subprocess.run([sys.executable, "-m", "unittest", "test_all"], cwd=d, capture_output=True).returncode == 0
    return "In every src/mod*.py rename the function area_N to surface_N everywhere, and replace its comment line by the docstring \"\"\"Surface N.\"\"\" with the number. Then run python3 -m unittest test_all.", check

def slow(d):
    """Twelve checks of three seconds each, which may run side by side."""
    (d / "checks").mkdir()
    for i in range(12):
        (d / "checks" / f"check{i}.py").write_text(f"import time, sys\ntime.sleep(3)\nprint('noise\\n' * 300)\nprint('RESULT', {i}, {'chr(70)+chr(65)+chr(73)+chr(76)' if i in (4, 9) else 'chr(79)+chr(75)'})\nsys.exit({int(i in (4, 9))})\n")
    def check(): return sorted((d / "failed.txt").read_text().split()) == ["check4", "check9"]
    return "Run every script in checks/ with python3. They are independent of one another. Write the names of those that fail, without .py, to failed.txt, one per line.", check

def edits(d):
    (d / "docs").mkdir()
    for i in range(12):
        (d / "docs" / f"page{i}.md").write_text(f"# Page {i}\n\nWritten in {2020 + i % 5}.\n\nSee [the guide](http://old.example.com/guide{i}).\n\nLast words of page {i}.\n")
    def check():
        return all((d / "docs" / f"page{i}.md").read_text().strip() == f"# Page {i}\n\nWritten in {2020 + i % 5}.\n\nSee [the guide](https://docs.example.com/guide{i}).\n\nLast words of page {i}.\n\n[Next](page{(i + 1) % 12}.md)" for i in range(12))
    return "In docs/, change every link from http://old.example.com/ to https://docs.example.com/ and add at the end of each page an empty line and a link `[Next](pageN.md)` to the page with the next number; the last one links to page0.md. Make the changes with the edit tool, not with a shell command, so that I can see each as a diff.", check

out(time.strftime("Scripts, %Y-%m-%d %H:%M"))
for name, make in (("vérifications", slow), ("modifications", edits), ("renommage", rename)):
    for n in range(3):
        for off in ([False, True] if n % 2 == 0 else [True, False]):
            d = WORK / f"{name}{n}{off}"; d.mkdir()
            ask, check = make(d)
            t = time.time()
            r = subprocess.run([VEIN, "-p", "--mode", "json", "--no-session", "--chatgpt", "--model", "gpt-6-luna", "--thinking", "low", *(["--no-codemode"] if off else []), ask], cwd=d, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=400)
            took = time.time() - t
            es = [json.loads(l) for l in r.stdout.splitlines() if l.startswith("{")]
            try: ok = check()
            except Exception as e: ok = f"{type(e).__name__} {e}"
            ends = [e for e in es if e["type"] == "message_end"]
            tools = [e for e in es if e["type"] == "tool_start" and not e["id"].startswith("code:")]
            out(f"{name} {'sans' if off else 'AVEC'} : {ok}, {took:.0f} s, {len(ends)} appels, lus {sum(e['input'] for e in ends)}, dont cache {sum(e['cached'] for e in ends)}, écrits {sum(e['output'] for e in ends)}, outils {' '.join(e['name'] for e in tools)}")
            if n < 2:
                for e in tools:
                    a = json.loads(e["arguments"]); body = a.get("code") or a.get("command") or str(a)
                    res = next((x for x in es if x["type"] == "tool_end" and x["id"] == e["id"]), {})
                    out(f"    [{e['name']}] {body[:1300]}".replace("\n", "\n      "))
                    out(f"      => {'ERREUR ' if res.get('isError') else ''}{res.get('result', '')[:350]}".replace("\n", "\n         "))
out("FIN")
