#!/usr/bin/env python3
"""pi and Vein build the same Next.js app, step by step, on this computer's ChatGPT plan. A judge that
neither agent sees then tests the app. Works in ~/.cache/vein-next only; never reads a sign-in.

    python3 course-next.py [runs]        writes rapport-petit.txt and resultats-petit/ next to this file"""
import json, os, re, shutil, signal, subprocess, sys, tarfile, threading, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True

WORK = Path.home() / ".cache" / "vein-petit"
RUNS = int(sys.argv[1]) if len(sys.argv) > 1 else 3
WHO = os.environ.get("QUI", "rien,cle,entete,vein,pi").split(",")
AT_ONCE = int(os.environ.get("ENSEMBLE", 5))
MODEL, THINK = os.environ.get("MODELE", "gpt-6-luna"), os.environ.get("REFLEXION", "medium")
STEPS = json.loads((HERE / "petit-etapes.json").read_text(encoding="utf-8"))[: int(os.environ.get("ETAPES", 99))]
LIMIT = 1200  # seconds for one step
KEEP = HERE / "resultats-petit"
VEIN = str(HERE / "vein-linux-x86_64") if os.environ.get("VEIN_ICI") else str(WORK / "vein")
ACCOUNT = {"vein": os.environ.get("VEIN_COMPTE", "--chatgpt").split(), "pi": os.environ.get("PI_COMPTE", "--provider openai-codex").split()}
PI = os.environ["PI_PROG"].split() if "PI_PROG" in os.environ else ["node", str(WORK .parent / "vein-next/pi/node_modules/@earendil-works/pi-coding-agent/dist/bundle/cli.js")]
lines = []


def out(text=""):
    print(text, flush=True)
    lines.append(text)
    (HERE / "rapport-petit.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


def command(who, step, prompt, sessions):
    """Both as they come, without what this user may have added to either."""
    more = ["-c"] if step else []
    if who != "pi":
        if who in ("avant", "bref"):  # the same program with the instructions it had before
            more = ["--system-prompt", (HERE / "consignes-avant.txt").read_text(encoding="utf-8"), *more]
        return [VEIN, "-p", "--mode", "json", *ACCOUNT["vein"], "--model", MODEL, "--thinking", THINK, "--no-web", "--no-skills", "--no-mcp", *more, "--", prompt]
    return [*PI, "-p", "--mode", "json", *ACCOUNT["pi"], "--model", MODEL, "--thinking", THINK, "--session-dir", str(sessions), "--no-extensions", "--no-skills", "--no-prompt-templates", "--no-mcp", "--no-approve", *more, "--", prompt]


def settings(who):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    env["VEIN_ESSAI"] = {"rien": "-", "cle": "k", "entete": "h"}.get(who, "kh")
    return env


def own(pid):
    """Processor seconds of the agent itself, without its commands, and its peak memory in MB."""
    try:
        cpu = sum(map(int, Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[11:13])) / os.sysconf("SC_CLK_TCK")
        peak = int(re.search(r"VmHWM:\s+(\d+)", Path(f"/proc/{pid}/status").read_text())[1]) / 1024
        return cpu, peak
    except (OSError, TypeError):
        return None


def one_step(who, app, step, prompt, sessions, log):
    t0 = time.time()
    p = subprocess.Popen(command(who, step, prompt, sessions), cwd=app, env=settings(who), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)
    seen, errors, over = [0, 0], [], threading.Event()

    def watch():
        while not over.wait(0.05):
            got = own(p.pid)
            if got:
                seen[0], seen[1] = got
            if time.time() - t0 > LIMIT:
                os.killpg(p.pid, signal.SIGKILL)
                return

    threading.Thread(target=watch, daemon=True).start()
    threading.Thread(target=lambda: errors.append(p.stderr.read()), daemon=True).start()
    n = dict(calls=0, tools=0, failed=0, input=0, cached=0, output=0, retries=0, tool_s=0.0)
    began, wrong = {}, ""
    for line in p.stdout:
        now = time.time()
        try:
            e = json.loads(line)
        except ValueError:
            continue
        kind = e.get("type")
        if kind in ("tool_start", "tool_execution_start"):
            n["tools"] += 1
            began[e.get("id") or e.get("toolCallId")] = now
        elif kind in ("tool_end", "tool_execution_end"):
            n["failed"] += bool(e.get("isError"))
            n["tool_s"] += now - began.pop(e.get("id") or e.get("toolCallId"), now)
        elif kind in ("retry", "auto_retry_start"):
            n["retries"] += 1
        elif kind == "message_end":
            m = e.get("message")
            if m is None:
                n["calls"] += 1
                n["input"] += e["input"]
                n["cached"] += e.get("cached", 0)
                n["output"] += e["output"]
            elif m.get("role") == "assistant":
                u = m.get("usage") or {}
                n["calls"] += 1
                n["input"] += u.get("input", 0) + u.get("cacheRead", 0) + u.get("cacheWrite", 0)
                n["cached"] += u.get("cacheRead", 0)
                n["output"] += u.get("output", 0)
                wrong = m.get("errorMessage") or "" if m.get("stopReason") in ("error", "aborted") else ""
        if kind not in ("text_delta", "message_update"):
            log.write(line)
    code = p.wait()
    over.set()
    time.sleep(0.1)
    n.update(seconds=time.time() - t0, cpu=seen[0], rss=seen[1], code=code)
    if code or wrong:
        n["error"] = (wrong or (errors or [""])[0])[-400:]
    return n


def stop_leftovers(app):
    """Servers that an agent left running in its folder would disturb the next run."""
    left = 0
    for p in Path("/proc").glob("[0-9]*"):
        try:
            cwd = os.readlink(p / "cwd")
        except OSError:
            continue
        if cwd.startswith(str(app)) and int(p.name) != os.getpid():
            try:
                os.kill(int(p.name), signal.SIGKILL)
                left += 1
            except OSError:
                pass
    return left


def version(c):
    r = subprocess.run(c, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    return (r.stdout + r.stderr).strip().splitlines()[-1:] or ["?"]


WORK.mkdir(parents=True, exist_ok=True)
if not os.environ.get("VEIN_ICI"):
    shutil.copyfile(HERE / "vein-linux-x86_64", VEIN)
    os.chmod(VEIN, 0o755)
shutil.rmtree(KEEP, ignore_errors=True)
KEEP.mkdir()
out(f"Petit projet, {time.strftime('%Y-%m-%d %H:%M')}, {MODEL}, réflexion {THINK}, {RUNS} fois chacun")
HEAD = lambda: out(f"node {version(['node', '--version'])[0]}, pi {version([*PI, '--version'])[0]}, {os.cpu_count()} coeurs")
base = WORK / "base"


def free():
    return shutil.disk_usage(WORK).free / 1e9


def pi_ready():
    """pi's newest version, installed here in Linux so that both run on the same system and disk. It
    uses the sign-in the user made with pi on Windows, in place: this script never opens it."""
    if "PI_PROG" in os.environ:
        return
        (WORK.parent / "vein-next/pi").mkdir(parents=True, exist_ok=True)
    r = subprocess.run(["npm", "install", "--prefix", str(WORK.parent / "vein-next/pi"), "--no-audit", "--no-fund", "@earendil-works/pi-coding-agent@1.12.0"], capture_output=True, text=True)
    if r.returncode:
        sys.exit(out("pi ne s'installe pas : " + r.stderr[-600:]))
    if "luna" not in listed():
        os.environ["PI_CODING_AGENT_DIR"] = str(Path(*HERE.parts[:5]) / ".pi/agent")  # /mnt/c/Users/NAME
    if "luna" not in listed():
        sys.exit(out("pi ne propose pas GPT-6 Luna : " + listed()[-600:]))


def listed():
    r = subprocess.run([*PI, "--no-extensions", "--list-models", "luna"], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=120)
    return r.stdout + r.stderr


pi_ready()
HEAD()
out("pi : " + " | ".join(l.strip() for l in listed().splitlines()[:4]))
if free() < 2:
    sys.exit(out(f"Pas assez de place : {free():.1f} Go"))
if True:
    shutil.rmtree(base, ignore_errors=True)
    base.mkdir()
    with tarfile.open(HERE / "petit.tgz") as t:
        t.extractall(base, filter="data")
out()
def judge(app):
    r = subprocess.run([sys.executable, str(HERE / "petit-juge.py")], cwd=app, capture_output=True, text=True, timeout=120)
    try:
        return [(n, ok, "") for n, ok in json.loads(r.stdout.splitlines()[-1])]
    except (ValueError, IndexError):
        return [("le projet ne démarre pas", False, r.stderr[-200:])]


results, lock = [], threading.Lock()


def one_run(job):
    who, run, port = job
    app, sessions = WORK / f"{who}-{run}" / "board", WORK / f"{who}-{run}" / "sessions"
    shutil.rmtree(app.parent, ignore_errors=True)
    app.parent.mkdir()
    shutil.copytree(base, app, symlinks=True, ignore=shutil.ignore_patterns("node_modules"))
    subprocess.run("git init -q && git add -A && git -c user.name=x -c user.email=x@x commit -qm start", shell=True, cwd=app)
    steps = []
    with open(KEEP / f"{who}-{run}.jsonl", "w", encoding="utf-8") as log:
        for i, prompt in enumerate(STEPS):
            steps.append(one_step(who, app, i, prompt, sessions, log))
            s = steps[-1]
            with lock:
                out(f"  {who} {run}, étape {i + 1} : {s['seconds']:.0f} s, {s['calls']} appels, {s['input'] / 1000:.0f}k lus{', ERREUR ' + s['error'] if 'error' in s else ''}")
    stop_leftovers(app)
    checks = judge(app)
    total = {k: sum(s[k] for s in steps) for k in ("seconds", "calls", "tools", "failed", "input", "cached", "output", "retries", "tool_s", "cpu")}
    total["rss"] = max(s["rss"] for s in steps)
    files = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=app, capture_output=True, text=True).stdout.splitlines()
    with tarfile.open(KEEP / f"{who}-{run}.tgz", "w:gz") as t:
        for f in files:
            (app / f).is_file() and t.add(app / f, f)
    good = sum(ok for _, ok, _ in checks)
    with lock:
        results.append(dict(who=who, run=run, total=total, steps=steps, checks=checks, good=good))
        (KEEP / "resultats.json").write_text(json.dumps(results, indent=1, ensure_ascii=False), encoding="utf-8")
        out(f"{who} {run} : {good} sur {len(checks)}, {total['seconds'] / 60:.1f} min, {total['calls']} appels, {total['tools']} outils ({total['failed']} en erreur), {total['input'] / 1000:.0f}k tokens lus dont {total['cached'] / 1000:.0f}k en cache, {total['output'] / 1000:.1f}k écrits, processeur {total['cpu']:.2f} s, mémoire {total['rss']:.0f} Mo")
        for name, ok, note in checks:
            ok or out(f"    raté : {name} {note}".rstrip()[:300])
    shutil.rmtree(app.parent, ignore_errors=True)


from concurrent.futures import ThreadPoolExecutor

jobs = [(who, run + 1, 3460 + 10 * run + i) for run in range(RUNS) for i, who in enumerate(WHO)]
with ThreadPoolExecutor(AT_ONCE) as pool:
    for f in [pool.submit(one_run, j) for j in jobs]:
        try:
            f.result()
        except Exception as e:
            out(f"ERREUR {type(e).__name__}: {e}")
out()
for who in WHO:
    t = [r["total"] for r in results if r["who"] == who]
    if t:
        mean = lambda k: sum(x[k] for x in t) / len(t)
        # What it costs next to a token read afresh: from the cache a tenth, written five times as much.
        cost = mean("input") - 0.9 * mean("cached") + 5 * mean("output")
        out(f"{who:9} lus {mean('input') / 1000:5.0f}k ({min(x['input'] for x in t) / 1000:.0f} à {max(x['input'] for x in t) / 1000:.0f}), cache {100 * mean('cached') / max(mean('input'), 1):3.0f} %, écrits {mean('output') / 1000:4.1f}k, coût {cost / 1000:4.0f}, appels {mean('calls'):3.0f}, {mean('seconds') / 60:.1f} min, juge {sum(r['good'] for r in results if r['who'] == who) / len(t):.1f} sur {len(results[0]['checks'])}")
out("FIN")
