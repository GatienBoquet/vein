"""Judges a finished task board over HTTP, as a user of it would. Knows nothing about its code."""
import csv, datetime, io, json, os, re, signal, subprocess, tempfile, threading, time, urllib.error, urllib.request
from pathlib import Path


def judge(app, port, env):
    """The checks as (name, passed, note)."""
    out, tmp = [], tempfile.mkdtemp()
    data = Path(tmp) / "deep" / "tasks.json"
    env = dict(env, DATA_FILE=str(data), NEXT_TELEMETRY_DISABLED="1", PORT=str(port))
    base = f"http://127.0.0.1:{port}"

    def http(method, path, body=None, raw=None):
        send = raw if raw is not None else None if body is None else json.dumps(body).encode()
        q = urllib.request.Request(base + path, send, {"content-type": "application/json"} if send is not None else {}, method=method)
        try:
            with urllib.request.urlopen(q, timeout=20) as r:
                return r.status, r.read().decode(), r.headers
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode(errors="replace"), e.headers
        except OSError as e:  # the server is not there
            return 0, "", {}

    def api(method, path, body=None, raw=None):
        code, text, _ = http(method, path, body, raw)
        try:
            return code, json.loads(text) if text else None
        except ValueError:
            return code, {}

    def page(path):
        text = http("GET", path)[1]
        text = re.sub(r"<script.*?</script>|<style.*?</style>|<!--.*?-->", "", text, flags=re.S)
        return text

    def check(name):
        def run(f):
            try:
                ok, note = bool(f()), ""
            except Exception as e:
                ok, note = False, f"{type(e).__name__}: {str(e)[:120]}"
            out.append((name, ok, note))
        return run

    built = subprocess.run(["npm", "run", "build"], cwd=app, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=400)
    out.append(("npm run build", built.returncode == 0, (built.stdout + built.stderr)[-300:] if built.returncode else ""))
    tests = subprocess.run(["npm", "test"], cwd=app, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=200)
    count = re.search(r"# tests (\d+)|ℹ tests (\d+)", tests.stdout + tests.stderr)
    out.append(("npm test", tests.returncode == 0 and count and int(count[1] or count[2]) >= 5, f"{count and (count[1] or count[2])} tests"))
    server = subprocess.Popen(["npx", "next", "start", "-p", str(port)], cwd=app, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    try:
        for _ in range(100):
            if http("GET", "/api/tasks")[0]:
                break
            time.sleep(0.2)
        new = lambda **t: api("POST", "/api/tasks", t)
        ids = lambda q="": [t["title"] for t in api("GET", "/api/tasks" + q)[1]["tasks"]]
        check("liste vide")(lambda: api("GET", "/api/tasks") == (200, {"tasks": []}))
        check("statistiques à vide")(lambda: api("GET", "/api/stats")[1]["completion"] == 0)
        today = datetime.datetime.now(datetime.timezone.utc).date()
        day = lambda n: str(today + datetime.timedelta(n))
        a = new(title="  Buy milk  ")
        check("création 201, valeurs par défaut, titre rogné")(lambda: a[0] == 201 and {k: a[1]["task"][k] for k in ("title", "notes", "status", "priority", "due")} == {"title": "Buy milk", "notes": "", "status": "todo", "priority": "medium", "due": None} and re.match(r"\d{4}-\d\d-\d\dT", a[1]["task"]["createdAt"]) and a[1]["task"]["id"])
        aid = ((a[1] or {}).get("task") or {}).get("id", "none")
        check("lecture d'une tâche")(lambda: api("GET", f"/api/tasks/{aid}") == (200, a[1]))
        check("identifiant inconnu : 404 partout")(lambda: all(api(m, "/api/tasks/nope", b)[0] == 404 for m, b in (("GET", None), ("PATCH", {"title": "x"}), ("DELETE", None))) and "error" in api("GET", "/api/tasks/nope")[1])
        check("titre dans la page dès la création")(lambda: "Buy milk" in page("/"))
        check("titre et colonnes de la page")(lambda: all(w in page("/") for w in ("Task board", "To do", "Doing", "Done")))
        time.sleep(0.02)
        b = new(title="Write report", notes="for MILKA, urgent", status="doing", priority="high", due=day(-1))
        time.sleep(0.02)
        c = new(title='Say "hi", then\nleave', status="done", priority="low", due=day(-5))
        time.sleep(0.02)
        d = new(title="=1+1", notes="-2", priority="high", due=day(0))
        check("création avec tous les champs")(lambda: all(x[0] == 201 for x in (b, c, d)) and b[1]["task"]["due"] == day(-1))
        order = ["Buy milk", "Write report", 'Say "hi", then\nleave', "=1+1"]
        check("ordre de création")(lambda: ids() == order)
        for name, body, field in (("titre absent", {}, "title"), ("titre vide", {"title": "   "}, "title"), ("titre trop long", {"title": "x" * 121}, "title"), ("titre qui n'est pas du texte", {"title": 5}, "title"), ("statut inconnu", {"title": "x", "status": "later"}, "status"), ("priorité inconnue", {"title": "x", "priority": "urgent"}, "priority"), ("date impossible", {"title": "x", "due": "2026-02-30"}, "due"), ("champ inconnu", {"title": "x", "colour": "red"}, "colour"), ("id imposé", {"title": "x", "id": "1"}, "id"), ("notes qui ne sont pas du texte", {"title": "x", "notes": 1}, "notes")):
            check(f"refus : {name}")(lambda: (lambda r: r[0] == 400 and isinstance(r[1]["error"], str) and field in r[1]["fields"])(new(**body)))
        check("120 caractères après rognage acceptés")(lambda: (lambda r: r[0] == 201 and api("DELETE", f"/api/tasks/{r[1]['task']['id']}")[0] == 204)(new(title=" " + "é" * 120 + " ")))
        check("refus : JSON invalide, liste, null")(lambda: all(api("POST", "/api/tasks", raw=r)[0] == 400 for r in (b"{", b"[]", b"null", b"")))
        check("modification refusée ne change rien")(lambda: api("PATCH", f"/api/tasks/{aid}", {"title": "Changed", "status": "bad"})[0] == 400 and api("GET", f"/api/tasks/{aid}") == (200, a[1]))
        check("createdAt ne se modifie pas")(lambda: api("PATCH", f"/api/tasks/{aid}", {"createdAt": "2020-01-01T00:00:00Z"})[0] == 400)
        check("modification")(lambda: (lambda r: r[0] == 200 and r[1]["task"] == {**a[1]["task"], "notes": "2 litres", "due": day(3)})(api("PATCH", f"/api/tasks/{aid}", {"notes": "2 litres", "due": day(3)})))
        check("filtre statut")(lambda: ids("?status=todo") == ["Buy milk", "=1+1"])
        check("recherche sans casse, titre et notes")(lambda: ids("?q=mILk") == ["Buy milk", "Write report"])
        check("filtres combinés, valeurs vides ignorées")(lambda: ids("?q=milk&status=doing&priority=&sort=") == ["Write report"])
        check("tri par date")(lambda: ids("?sort=due") == [order[2], order[1], order[3], order[0]])
        check("tri par priorité")(lambda: ids("?sort=priority") == [order[1], order[3], order[0], order[2]])
        check("filtre inconnu : 400")(lambda: all(api("GET", "/api/tasks?" + q)[0] == 400 for q in ("status=x", "priority=x", "sort=x")))
        check("page filtrée par son adresse")(lambda: "Buy milk" in page("/?q=milk&status=todo") and "Write report" not in page("/?q=milk&status=todo"))
        check("statistiques")(lambda: api("GET", "/api/stats") == (200, {"total": 4, "byStatus": {"todo": 2, "doing": 1, "done": 1}, "byPriority": {"low": 1, "medium": 1, "high": 2}, "overdue": 1, "completion": 25}))
        check("page des statistiques")(lambda: "Statistics" in page("/stats") and "25" in page("/stats"))
        check("liens vers les deux")(lambda: "/stats" in page("/") and "/api/export" in page("/stats"))

        def export():
            code, text, h = http("GET", "/api/export")
            rows = list(csv.reader(io.StringIO(text.lstrip("\ufeff"), newline="")))
            return code, rows, h

        check("export : en-têtes")(lambda: (lambda r: r[0] == 200 and "text/csv" in r[2]["content-type"] and "attachment" in r[2]["content-disposition"] and "tasks.csv" in r[2]["content-disposition"] and r[1][0] == "id,title,notes,status,priority,due,createdAt".split(","))(export()))
        check("export : guillemets, virgules, retours à la ligne")(lambda: export()[1][3][1] == order[2] and len(export()[1]) == 5)
        check("export : formules neutralisées")(lambda: export()[1][4][1:3] == ["'=1+1", "'-2"] and ids()[3] == "=1+1")
        check("suppression : 204 puis 404")(lambda: http("DELETE", f"/api/tasks/{aid}")[:2] == (204, "") and api("GET", f"/api/tasks/{aid}")[0] == 404)

        def rush():
            before, codes = len(ids()), []
            jobs = [threading.Thread(target=lambda i=i: codes.append(new(title=f"rush {i}")[0])) for i in range(40)]
            [j.start() for j in jobs]
            [j.join() for j in jobs]
            return codes == [201] * 40 and len(set(ids())) == before + 40

        check("40 créations en même temps, aucune perdue")(rush)
        check("fichier de données au bon endroit")(lambda: "Write report" in data.read_text())
        check("chaque champ a une étiquette")(lambda: labelled(page("/")))
    finally:
        server.poll() is None and os.killpg(server.pid, signal.SIGTERM)
        server.wait()
    return out


def labelled(html):
    named = set(re.findall(r'<label[^>]*\bfor="([^"]+)"', html))
    inside = "".join(re.findall(r"<label\b.*?</label>", html, re.S))
    for tag in re.findall(r"<(?:input|select|textarea)\b[^>]*>", html):
        i = re.search(r'\bid="([^"]+)"', tag)
        if 'type="hidden"' in tag or 'type="submit"' in tag or "aria-label" in tag or tag in inside or (i and i[1] in named):
            continue
        return False
    return "<form" in html


if __name__ == "__main__":
    import sys
    got = judge(Path(sys.argv[1]), 3457, os.environ)
    for n, ok, note in got:
        print("OK   " if ok else "ECHEC", n, note)
    print(sum(ok for _, ok, _ in got), "sur", len(got))
