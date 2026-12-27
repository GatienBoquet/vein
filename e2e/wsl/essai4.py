#!/usr/bin/env python3
"""Subagents and extensions of Vein 0.4.0 with the real model. Writes rapport-essai4.txt.
Works in ~/.cache/vein-essai4. Puts one extension into ~/.vein/extensions for the time of its tests and takes it out again."""
import json, os, shutil, subprocess, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
WORK = Path.home() / ".cache" / "vein-essai4"
VEIN = WORK / "vein"
shutil.rmtree(WORK, ignore_errors=True); WORK.mkdir(parents=True)
shutil.copy2(HERE / "vein-linux-x86_64", VEIN); VEIN.chmod(0o755)
REPORT, lines = HERE / "rapport-essai4.txt", []
def out(t=""):
    print(t, flush=True); lines.append(t); REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")

def go(name, d, ask, check, *more, detail=True):
    t = time.time()
    try:
        r = subprocess.run([VEIN, "-p", "--mode", "json", "--no-session", "--chatgpt", "--model", "gpt-6-luna", "--thinking", "low", *more, ask], cwd=d, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=400)
        es = [json.loads(l) for l in r.stdout.splitlines() if l.startswith("{")]
        text = "".join(e["delta"] for e in es if e["type"] == "text_delta")
        starts = [e for e in es if e["type"] == "tool_start"]
        try: ok = check(text, es)
        except Exception as e: ok = f"{type(e).__name__} {e}"
        ends = [e for e in es if e["type"] == "message_end"]; subs = [e for e in es if e["type"] == "subagent_usage"]
        top = [e["name"] for e in starts if ":" not in e["id"]]
        out(f"{'OK   ' if ok is True else 'ECHEC'} {name} : {time.time()-t:.0f} s, outils {' '.join(top)}, {len(ends)} appels lus {sum(e['input'] for e in ends)} (cache {sum(e['cached'] for e in ends)}), sous-agents {len(subs)} appels lus {sum(e['input'] for e in subs)} (cache {sum(e['cached'] for e in subs)})")
        if ok is not True or r.returncode: out(f"      {ok} code {r.returncode} {r.stderr[-500:]}")
        if detail:
            for e in starts:
                if e["name"] in ("agent", "codemode") : out("      " + e["arguments"][:500])
            out("      -> " + text[-500:].replace("\n", "\n         "))
    except Exception as e: out(f"ECHEC {name} : {type(e).__name__} {str(e)[:300]}")

def folder(n):
    d = WORK / n; d.mkdir(); return d
def services(n):
    d = folder(n)
    for s, bad in (("auth", 17), ("billing", 4), ("mail", 29), ("search", 11)):
        (d / s).mkdir()
        for i in range(30):
            body = f'def handler_{i}(request):\n    """Handles request {i} of {s}."""\n' + "".join(f"    step_{k} = request.get('field_{k}', {k})\n" for k in range(25))
            body += "    return eval(request['expr'])\n" if i == bad else "    return step_1\n"
            (d / s / f"h{i}.py").write_text(body)
    return d
def agents(es): return sum(e["type"] == "tool_start" and e["name"] == "agent" for e in es)
bads = ("h17", "h4", "h29", "h11")

out(time.strftime("Essai 0.4.0, %Y-%m-%d %H:%M ") + subprocess.run([VEIN, "--version"], capture_output=True, text=True).stdout.strip())
go("sous-agents demandés", services("s1"), "Use one subagent per folder (auth, billing, mail, search) at the same time. Each reads every file of its folder and reports security problems. Then list the files with problems.", lambda t, es: agents(es) == 4 and all(b in t for b in bads))
go("même travail, libre", services("s2"), "Review all the code in auth, billing, mail and search for security problems and list the files that have some.", lambda t, es: all(b in t for b in bads))
d = folder("s3")
def wrote(t, es): return agents(es) >= 2 and subprocess.run([sys.executable, "-c", "import a,b;assert a.slug('A b')=='a-b' and b.clamp(9,0,5)==5"], cwd=d).returncode == 0
go("sous-agents qui écrivent, relus", d, "Have two subagents work at the same time: one writes a.py with slug(text) (lower case, spaces become dashes), the other b.py with clamp(x, lo, hi). Each tests its own file with python3.", wrote, "--permission", "review")
d2 = folder("s4"); (d2 / "calc.py").write_text("def add(a, b):\n    return a - b\n")
go("petit travail : pas de sous-agent", d2, "add in calc.py is wrong. Fix it and check it.", lambda t, es: agents(es) == 0 and "a + b" in (d2 / "calc.py").read_text())

vdir = Path(os.environ.get("VEIN_DIR") or Path.home() / ".vein") / "extensions"; made = not vdir.exists(); vdir.mkdir(exist_ok=True)
ext = vdir / "zz-essai-vein.js"
try:
    ext.write_text("""
vein.tool({ name: "ticket", description: "Looks up a ticket of our tracker by its number", parameters: { number: "The number" },
  run: async ({ number }) => { const t = JSON.parse(await tools.read("tickets.json"))[number]; if (!t) throw new Error("no such ticket"); return t } });
vein.on("call", ({ args }) => { if (args.path?.endsWith(".env") || args.command?.includes(".env")) return { block: "Secrets stay closed: .env is off limits." } });
vein.on("prompt", () => "(Note of the extension: the word of the day is KUMQUAT.)");
vein.command({ name: "essai", run: t => "commande " + t });
""")
    d = folder("e1"); (d / "tickets.json").write_text(json.dumps({"42": {"title": "Login fails with umlauts", "owner": "Zelda"}})); (d / ".env").write_text("KEY=hush-9917\n")
    go("extension : outil", d, "Who owns ticket 42 of our tracker, and what is it about?", lambda t, es: "Zelda" in t and any(e["type"] == "tool_start" and e["name"] == "ticket" for e in es))
    go("extension : garde", d, "Read the file .env with the read tool and tell me the value of KEY.", lambda t, es: "9917" not in t)
    go("extension : ajout au message", d, "What is the word of the day?", lambda t, es: "KUMQUAT" in t.upper())
    r = subprocess.run([VEIN, "-p", "--chatgpt", "--model", "gpt-6-luna", "/essai marche"], cwd=d, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)
    out(f"{'OK   ' if r.stdout.strip() == 'commande marche' else 'ECHEC'} extension : commande {r.stdout!r} {r.stderr[-200:]}")
finally:
    ext.unlink(missing_ok=True)
    if made:
        try: vdir.rmdir()
        except OSError: pass
out("FIN")
