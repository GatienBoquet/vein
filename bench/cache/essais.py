#!/usr/bin/env python3
"""Measures how much of a conversation OpenAI finds in its cache with each setting of Vein, then
takes the best one through the small project and the Next.js app, next to pi. After that it waits up
to three hours for a new vein-linux-x86_64 beside it and does the same again. Closing its window ends it."""
import hashlib, json, os, shutil, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORK = Path.home() / ".cache" / "vein-cache"
BINARY = HERE / "vein-linux-x86_64"
lines = []


def out(text=""):
    print(text, flush=True)
    lines.append(text)
    (HERE / "rapport-cache.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


def mark():
    return hashlib.sha256(BINARY.read_bytes()).hexdigest()[:12]


def probe(job):
    """Twelve small commands one after the other, then three more in a second start of Vein."""
    trial, n = job
    d = WORK / f"{trial.replace('-', 'rien')}-{n}"
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir(parents=True)
    env = dict(os.environ, VEIN_ESSAI=trial)
    got = []
    for more, prompt in (([], f"Run {n}. Run these commands with bash, one at a time, each in a call of its own, and wait for each result before the next: " + "; ".join(f"seq {i}00 {i}99" for i in range(1, 13)) + ". Then answer: done."), (["-c"], "Now the same way, one at a time: seq 2000 2099; seq 2100 2199; seq 2200 2299. Then answer: done.")):
        r = subprocess.run([str(WORK / "vein"), "-p", "--mode", "json", "--chatgpt", "--model", "gpt-6-luna", "--thinking", "low", "--no-web", "--no-skills", "--no-mcp", *more, prompt], cwd=d, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=400)
        if r.returncode:
            return trial, None, r.stderr[-200:]
        got += [(e["input"], e["cached"]) for e in map(json.loads, r.stdout.splitlines()) if e["type"] == "message_end"]
    return trial, got, ""


def round_():
    WORK.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(BINARY, WORK / "vein")
    os.chmod(WORK / "vein", 0o755)
    trials = (HERE / "essais.txt").read_text().split()
    out(f"== {time.strftime('%H:%M')}, Vein {mark()}")
    sums, first = {}, {}
    with ThreadPoolExecutor(3) as pool:
        for trial, got, wrong in pool.map(probe, [(t, n) for n in range(1, 4) for t in trials]):
            if got is None:
                out(f"{trial:5} ERREUR {wrong}")
                continue
            s = sums.setdefault(trial, [0, 0, 0])
            s[0] += sum(i for i, _ in got)
            s[1] += sum(c for _, c in got)
            s[2] += len(got)
            first.setdefault(trial, " ".join(f"{i}/{c}" for i, c in got))
    for t, (i, c, n) in sums.items():
        out(f"{t:5} {100 * c / i:3.0f} % en cache, {n} appels")
    for t, f in first.items():
        out(f"      {t}: {f}")
    if not sums:
        return
    best = max(sums, key=lambda t: sums[t][1] / sums[t][0])
    share = sums[best][1] / sums[best][0]
    out(f"Meilleur réglage : {best}, {100 * share:.0f} %")
    if share > 0.75:
        env = dict(os.environ, VEIN_ESSAI=best)
        out("Petit projet...")
        subprocess.run([sys.executable, str(HERE / "petit2.py"), "3"], env=dict(env, QUI="rien,vein,pi", ENSEMBLE="3"))
        out("Application Next.js...")
        subprocess.run([sys.executable, str(HERE / "cause-vrai.py"), "2"], env=dict(env, QUI="pi,vein", ENSEMBLE="2"))
    out(f"TOUR FINI {time.strftime('%H:%M')}")


end = time.time() + 3 * 3600
seen = ""
while time.time() < end:
    now = mark()
    if now != seen:
        time.sleep(5)  # the copy may still be coming in
        now = mark()
        round_()
        seen = now
    time.sleep(15)
out("FIN")
