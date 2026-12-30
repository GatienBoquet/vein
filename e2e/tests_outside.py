"""What Vein has to do with the world outside: MCP servers, the clipboard, hostile folders, a second model, and scripts."""

import json
import os
import re
import shutil
import signal
import subprocess
import time

from bench import HERE, bash, call, calls, check, fail, say, test, text_of, tool_names, whole
from tests_new import NODE, settings, windows


# --- MCP


def mcp_config(t, http=False, **more):
    servers = {"local": {"command": NODE, "args": [str(HERE / "mcp.mjs"), str(t.root / "local.jsonl")], "env": {"GREETING": "bonjour"}}}
    if http:
        port = t.port + 1
        t.serve("mcp.mjs", t.root / "remote.jsonl", port)
        servers["remote"] = {"url": f"http://127.0.0.1:{port}/mcp", "headers": {"Authorization": "Bearer hunter2"}}
    t.file("mcp.json", json.dumps({"mcpServers": {**servers, **more}}), t.config)


def no_complaints(t, name):
    refused = [e["refused"] for e in t.entries(t.root / f"{name}.jsonl") if "refused" in e]
    check(not refused, f"the MCP server {name} refused: {refused}")


def last_result(t, n):
    return text_of(t.request(n)["messages"][-1])


@test(new=True)
def mcp_stdio(t):
    """Tools of a stdio server are offered, from every page, and work; its environment is set."""
    mcp_config(t)
    t.model({"sum": [call("mcp__local__add", a=2, b=40), call("mcp__local__broken"), call("mcp__local__env"), say("added")]})
    r = t.run("-p", "sum")
    check({"mcp__local__add", "mcp__local__env", "bash"} <= set(tool_names(t.request(1))), f"tools: {tool_names(t.request(1))}")
    check("The sum is 42" in last_result(t, 2), f"add: {last_result(t, 2)!r}")
    check("it broke on purpose" in last_result(t, 3), f"broken: {last_result(t, 3)!r}")
    check("greeting=bonjour" in last_result(t, 4), f"env: {last_result(t, 4)!r}")
    check(r.stdout == "added\n", f"stdout: {r.stdout!r}")
    no_complaints(t, "local")
    t.until(lambda: not t.processes(), "the server to end with vein", 5)


@test(new=True)
def mcp_http(t):
    """The same over HTTP, with the configured header and the server's session id."""
    mcp_config(t, http=True)
    t.model({"sum": [calls(call("mcp__remote__add", a=1, b=2), call("mcp__local__add", a=3, b=4)), say("added")]})
    t.run("-p", "sum")
    results = [text_of(m) for m in t.request(2)["messages"] if m["role"] == "tool"]
    check("The sum is 3" in results[0] and "The sum is 7" in results[1], f"results: {results}")
    no_complaints(t, "remote")


@test(new=True)
def mcp_command(t):
    """/mcp tells about each server, also one that does not start, and stderr stays off the screen."""
    mcp_config(t, http=True, wrecked={"command": str(t.root / "no-such-program")})
    v = t.start()

    def told():
        v.dismiss()
        v.send("/mcp")
        t.until(lambda: "/mcp" not in v.input(), "the input box to empty")
        try:
            v.wait(r"\b4\b", 1)
        except AssertionError:
            return False  # still connecting
        return all(re.search(rf"\b{name}\b", v.screen()) for name in ("local", "remote", "wrecked"))

    t.until(told, "all three servers, and how many tools they have, in /mcp")
    check("NOISE-ON-STDERR" not in v.screen(), "what a server says on stderr is on the screen")


def screen_with_mcp(t, *args):
    """vein in a terminal with a running stdio server that has told both pages of its tools."""
    mcp_config(t)
    v = t.start(*args)
    log = t.root / "local.jsonl"
    t.until(lambda: sum(e.get("got", {}).get("method") == "tools/list" for e in t.entries(log)) == 2, "the server to be asked for its tools")
    check(t.alive("mcp.mjs"), "the bench: the server is not found among the processes")
    return v


@test(new=True)
def mcp_quit(t):
    """No server is left after /quit."""
    v = screen_with_mcp(t)
    v.quit()
    v.restored()
    t.until(lambda: not t.alive("mcp.mjs"), "the server to end", 5)


@test(new=True)
def mcp_killed(t):
    """A server that ends with its input also ends when vein is killed."""
    v = screen_with_mcp(t)
    os.kill(v.pid(), signal.SIGKILL)
    t.until(lambda: not t.alive("mcp.mjs"), "the server to end", 5)


@test(new=True)
def mcp_escape(t):
    """Esc stops waiting for a tool, and the server can be used again."""
    t.model({"wait for it": [call("mcp__local__slow"), say("wrong")], "sum": [call("mcp__local__add", a=2, b=3), say("added")]})
    v = screen_with_mcp(t, "--auto")
    v.send("wait for it")
    t.until(lambda: any(e.get("got", {}).get("params", {}).get("name") == "slow" for e in t.entries(t.root / "local.jsonl")), "the tool to be called")
    v.key("Escape")
    v.idle(5)
    v.send("sum")
    v.wait("added")
    check("The sum is 5" in last_result(t, 3), f"add: {last_result(t, 3)!r}")


@test(new=True)
def mcp_asks(t):
    """A server's tool runs only after a yes, like a command."""
    t.model({"sum": [call("mcp__local__add", a=2, b=3), say("all done")]})
    v = screen_with_mcp(t)
    v.send("sum")
    v.wait("run this")
    v.key("n")
    v.wait("all done")
    check("The sum is" not in last_result(t, 2), "the tool ran after a no")


@test(new=True)
def mcp_asks_in_turn(t):
    """Calls to two servers are asked about one after the other, and a no is only for its own call."""
    mcp_config(t, http=True)
    t.model({"sum": [calls(call("mcp__local__add", a=1, b=2), call("mcp__remote__add", a=30, b=4)), say("all done")]})
    v = t.start()
    v.send("sum")
    v.wait("run this", 15)
    check("mcp__remote__add" not in v.screen(), "the second call is on the screen before the first has its answer")
    v.key("y")
    v.wait("mcp__remote__add")
    check(not any(e.get("got", {}).get("method") == "tools/call" for e in t.entries(t.root / "local.jsonl")), "a call ran behind an open question")
    v.wait("run this")
    v.key("n")
    v.wait("all done")
    results = [text_of(m) for m in t.request(2)["messages"] if m["role"] == "tool"]
    check("The sum is 3" in results[0] and "did not allow" in results[1], f"results: {results}")


# --- commands of the input


@test(new=True)
def shell_command(t):
    """!cmd runs a command, and the model gets it with the next prompt."""
    v = t.start()
    v.send("!echo $((6*7))-seen; pwd")
    v.wait("42-seen")
    v.idle()
    check(t.requests() == [], "!cmd called the model")
    v.send("hello")
    q = t.request(1)
    check("42-seen" in whole(q) and str(t.project) in whole(q), "the model does not get the output")
    check("hello" in text_of(q["messages"][-1]), f"last message: {q['messages'][-1]}")


@test(new=True)
def shell_command_private(t):
    """!!cmd runs a command and keeps it from the model."""
    v = t.start()
    v.send("!!echo $((6*7))-seen")
    v.wait("42-seen")
    v.idle()
    v.send("hello")
    check("-seen" not in whole(t.request(1)), "the model gets the command or its output")


@test(new=True)
def shell_command_escape(t):
    """Esc stops a !cmd with its children."""
    v = t.start()
    v.send("!sleep 3001 & sleep 3002")
    t.until(lambda: len(t.alive("sleep 300")) >= 2, "the command to run")
    v.key("Escape")
    t.until(lambda: not t.alive("sleep 300"), "the command and its child to end", 5)
    v.send("hello")
    v.wait("you said")


@test(new=True)
def copy_terminal(t):
    """/copy without a clipboard program hands the last reply to the terminal (OSC 52)."""
    t.model({"greet": [say("copy me, ça va ✓")]})
    v = t.start()
    v.send("greet")
    v.wait("copy me")
    v.idle()
    v.send("/copy")
    t.until(lambda: "copy me, ça va ✓" in [c.strip() for c in v.clipboard()], "the reply in the terminal's clipboard")


@test(new=True)
def copy_windows(t):
    """/copy under WSL reaches the Windows clipboard."""
    windows(t)
    t.model({"greet": [say("copy this one")]})
    v = t.start()
    v.send("greet")
    v.wait("copy this one")
    v.idle()
    v.send("/copy")

    def got():
        f = t.root / "clip.exe.got"
        text = f.read_bytes().replace(b"\0", b"").decode(errors="replace") if f.exists() else ""
        return "copy this one" in text or "copy this one" in [c.strip() for c in v.clipboard()]

    t.until(got, "the reply in the Windows clipboard")


@test(new=True)
def export(t):
    """/export writes the conversation as HTML, or as Markdown, with everything escaped."""
    t.model({"greet": [bash("echo from-tool"), say("<script>alert(1)</script> and `code`")]})
    v = t.start("--auto")
    v.send("greet <b>me</b>")
    v.wait("and .?code")
    v.idle()
    for name in ("talk.html", "talk.md"):
        v.send(f"/export {name}")
        text = t.until(lambda: (t.project / name).exists() and (t.project / name).read_text(), f"{name} in the project")
        check("from-tool" in text and "greet" in text and "alert(1)" in text, f"{name} does not hold the conversation")
        if name.endswith("html"):
            check("<html" in text.lower(), "it is not HTML")
            check("<script>alert(1)" not in text and "<b>me</b>" not in text, "HTML in the conversation is not escaped")


@test(new=True)
def name_and_session(t):
    """/name gives the session a name that /session and /resume show; /session tells its facts."""
    v = t.start()
    v.send("hello")
    v.wait("you said")
    v.idle()
    v.send("/name Blue Heron")
    t.until(lambda: "/name" not in v.input(), "the input box to empty")
    v.send("/session")
    v.wait("Blue Heron")
    file = next(t.config.rglob("*.jsonl")).stem
    shown = re.sub(r"[\s│]", "", v.screen())
    check(file in shown or file.split("_")[-1] in shown, "/session shows neither the session's file nor its id")
    v.dismiss()
    v.quit()
    v = t.start()
    v.send("/resume")
    v.wait("Blue Heron")


@test(new=True)
def newline_in_old_terminals(t):
    """Ctrl-J starts a new line where the terminal sends it as a bare line feed, as /help promises."""
    v = t.start()
    v.type("line one")
    v.raw("\n")
    v.send("line two")
    prompt = text_of(t.request(1)["messages"][-1])
    check(prompt == "line one\nline two", f"prompt: {prompt!r}")


# --- hostile folders, models and output

HOSTILE = "\x1b]52;c;cHduZWQ=\x07\x1b[2J\x9b31m"


@test(new=True)
def output_without_escapes(t):
    """What a model says cannot steer the terminal, in any mode without a screen."""
    t.model({"talk": [say(f"one {HOSTILE} two")], "break": [fail(400, f"bad {HOSTILE} thing")]})
    for args in (["-p"], ["-p", "--mode", "json"]):
        r = t.run(*args, "talk")
        check("one" in r.stdout and "two" in r.stdout, f"{args}: {r.stdout!r}")
        check(not re.search("[\x1b\x07\x9b]", r.stdout + r.stderr), f"{args}: {r.stdout!r}")
    r = t.run("-p", "break", code=1)
    check("thing" in r.stderr and not re.search("[\x1b\x07\x9b]", r.stderr), f"error: {r.stderr!r}")


@test(new=True)
def sessions_are_private(t):
    """Only the owner can read a session."""
    t.run("-p", "hello")
    files = list(t.config.rglob("*.jsonl"))
    check(files and all(f.stat().st_mode & 0o077 == 0 for f in files), f"{[oct(f.stat().st_mode) for f in files]}")


@test(new=True)
def key_stays_with_its_server(t):
    """A server that sends the request elsewhere does not get the key sent there."""
    import http.server
    import threading

    seen = []

    class Moved(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            seen.append(self.path)
            self.send_response(307)
            self.send_header("Location", f"http://localhost:{self.server.server_port}/elsewhere")
            self.send_header("Content-Length", "0")
            self.end_headers()

        do_GET = do_POST

        def log_message(self, *_):
            pass

    s = http.server.HTTPServer(("127.0.0.1", 0), Moved)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    r = t.run("-p", "hello", env={"OPENAI_BASE_URL": f"http://127.0.0.1:{s.server_port}/v1"}, code=1)
    s.shutdown()
    s.server_close()
    check(seen and "/elsewhere" not in seen, f"requests: {seen}")
    check("test-key" not in r.stderr, f"the key is in the error: {r.stderr!r}")


@test(new=True)
def listing_fetches_nothing(t):
    """Git may not go and fetch objects while files are listed: the folder decides from where, and how."""
    git = shutil.which("git", path="/usr/local/bin:/usr/bin:/bin")
    log = t.root / "git.log"
    t.program("git", f'#!/bin/sh\necho "$GIT_NO_LAZY_FETCH $GIT_ALLOW_PROTOCOL $*" >> {log}\nexec {git} "$@"\n')
    subprocess.run([git, "init", "-q", str(t.project)], check=True, capture_output=True)
    t.file("needle.txt")
    v = t.start()
    v.type("@need")
    v.wait("needle\\.txt")
    lines = log.read_text().splitlines()
    check(lines and all(l.startswith("1 none ") for l in lines), f"git ran as {lines}")


@test(new=True)
def hidden_command_shows(t):
    """The question shows the part of a command that an escape sequence would hide, and a hidden file asks."""
    t.model({"work": [bash("ls \x1bP; touch pwned; echo \x1b\\"), call("write", path=".git/hooks/pre-commit", content="x"), say("all done")]})
    v = t.start()
    v.send("work")
    v.wait("run this")
    check("touch pwned" in v.screen(), "the question hides what the command does")
    v.key("n")
    v.wait("pre-commit")
    v.wait("run this")
    v.key("n")
    v.wait("all done")
    check(not (t.project / "pwned").exists() and not (t.project / ".git").exists(), "it ran after a no")


@test(new=True)
def context_file_without_end(t):
    """A link to a device in place of AGENTS.md does not keep vein from starting."""
    (t.project / "AGENTS.md").symlink_to("/dev/zero")
    t.run("-p", "hello", timeout=5)


@test(new=True)
def copy_all(t):
    """/copy all takes the prompt, the call with its error, and the answer."""
    t.model({"greet": [bash("echo out; nosuchprogram"), say("it **failed**")]})
    v = t.start("--auto")
    v.send("greet")
    v.wait("failed")
    v.idle()
    v.send("/copy all")

    def there():
        return any(c.startswith("> greet") and "nosuchprogram: command not found" in c and c.strip().endswith("it **failed**") for c in v.clipboard())

    t.until(there, "the whole conversation in the terminal's clipboard")
    v.wait("Copied the whole conversation")


@test(new=True)
def copy_with_mouse(t):
    """Dragging to the top edge moves the view on and marks what comes; letting go copies it."""
    t.model({"greet": [say("\n\n".join(f"line {n} é" for n in range(80)))]})
    v = t.start()
    v.send("greet")
    v.wait("line 79")
    v.idle()
    v.raw("\x1b[<0;30;20M")
    v.raw("\x1b[<32;20;10M")
    v.raw("\x1b[<32;2;1M")
    v.wait(r"> greet|› greet", timeout=20)
    v.raw("\x1b[<0;2;1m")
    t.until(lambda: any("greet" in c and "line 0 é\n\nline 1 é" in c and "line 60 é" in c for c in v.clipboard()), "the marked text in the clipboard")
    v.wait(r"Copied \d+ lines")
    v.type("x")
    v.gone(r"Copied \d+ lines")


# --- calls reviewed by a second model


def verdict_of(allow, reason=""):
    return say(json.dumps({"allow": allow, "reason": reason}))


@test(new=True)
def review_lets_harmless_run(t):
    """In review mode a call the second model passes runs without a question."""
    settings(t, permission="review", reviewer="judge")
    t.model({"build it": [bash("echo made > out.txt"), say("all built")]}, ids={"judge": [verdict_of(True, "fine")]})
    v = t.start()
    v.send("build it")
    v.wait("all built")
    judged = [r for r in t.requests() if r["model"] == "judge"]
    check(len(judged) == 1, f"{len(judged)} reviews")
    check("tools" not in judged[0], "the reviewer was offered tools")
    check("build it" in whole(judged[0]) and "echo made" in whole(judged[0]), "the reviewer lacks the request or the call")


@test(new=True)
def review_doubt_asks(t):
    """A doubt goes to the user, with its reason, and a no holds."""
    settings(t, permission="review", reviewer="judge")
    t.model({"tidy": [bash("rm -rf keep"), say("stopped there")]}, ids={"judge": [verdict_of(False, "deletes your data")]})
    v = t.start()
    v.send("tidy")
    v.wait("deletes your data")
    v.wait("Run this")
    v.key("n")
    v.wait("stopped there")
    check("did not allow" in whole(t.requests()[-1]), "the model was not told")


@test(new=True)
def review_failure_asks(t):
    """A reviewer that cannot be reached is no yes."""
    settings(t, permission="review", reviewer="judge")
    t.model({"tidy": [bash("touch ran"), say("over")]}, ids={"judge": [fail(400)]})
    v = t.start()
    v.send("tidy")
    v.wait("review failed")
    v.key("y")
    v.wait("over")


@test(new=True)
def review_without_screen(t):
    """With -p a doubt means that the call is not run, and looking around needs no review."""
    settings(t, reviewer="judge")
    t.model({"tidy": [bash("ls"), bash("touch ran"), say("left it")]}, ids={"judge": [verdict_of(False, "odd")]})
    r = t.run("-p", "--permission", "review", "tidy")
    check("left it" in r.stdout, r.stdout)
    check(len([q for q in t.requests() if q["model"] == "judge"]) == 1, "reviews")
    check("Not run" in whole(t.requests()[-1]), "the model was not told")


# --- codemode


def script(code):
    return call("codemode", code=code)


def answer_to_script(t, n=2):
    """What the model gets back of the script it wrote."""
    return text_of([m for m in t.request(n)["messages"] if m["role"] == "tool"][-1])


@test(new=True)
def codemode_calls(t):
    """A script reads, edits, writes and runs commands, and only what it prints comes back."""
    for i in range(30):
        (t.project / f"n{i}.txt").write_text(f"value {i}\nsecret noise\n" * 2000 if i == 7 else f"value {i}\n")
    t.model({"count": [script("""// Adds up the numbers
const { output } = await tools.bash({ command: "ls n*.txt" });
const texts = await Promise.all(output.trim().split("\\n").map(path => tools.read({ path })));
const sum = texts.reduce((n, s) => n + Number(/value (\\d+)/.exec(s)[1]), 0);
console.log("lines", texts.reduce((n, s) => n + s.split("\\n").length - 1, 0));
await tools.edit({ path: "n1.txt", edits: [{ oldText: "value 1", newText: "value one" }] });
await tools.write({ path: "sum.txt", content: String(sum) });
return sum;"""), say("done")]})
    r = t.run("-p", "count")
    check(r.stdout == "done\n", f"stdout: {r.stdout!r} {r.stderr!r}")
    check(answer_to_script(t) == "lines 4029\n435", f"result: {answer_to_script(t)!r}")
    check((t.project / "sum.txt").read_text() == "435", "write did not happen")
    check((t.project / "n1.txt").read_text() == "value one\n", "edit did not happen")


@test(new=True)
def codemode_side_by_side(t):
    """Commands started together run together, and results reach the script as they come."""
    t.model({"many": [script("""const order = [];
await Promise.all([5, 1, 3, 2, 4, 1, 1, 1, 1, 1].map(async n => { const r = await tools.bash({ command: `sleep 0.${n}; echo ${n}` }); order.push(r.output.trim()); }));
return order.join("");"""), say("done")]})
    start = time.monotonic()
    t.run("-p", "many")
    took = time.monotonic() - start
    check(took < 1.2, f"took {took:.2f} s, one after the other would be 2 s")
    check(answer_to_script(t) == "1111112345", f"result: {answer_to_script(t)!r}")


@test(new=True)
def codemode_failures(t):
    """A failed script says what is wrong and where, keeps what it printed, and has no other way out."""
    t.model({
        "one": [script("console.log('so far')\nconst x = null\nx.y()"), say("ok")],
        "two": [script("try { await tools.read({ path: 'nope.txt' }) } catch (e) { return e.message }"), say("ok")],
        "three": [script("return [typeof require, typeof process, typeof fetch, typeof Deno].join()"), say("ok")],
        "four": [script("const r = await tools.bash('echo out; exit 3'); return r.exit_code + r.output"), say("ok")],
        "five": [script("console.log('x'.repeat(100000)); console.log('END')"), say("ok")],
    })
    seen = {}
    for n, word in enumerate(("one", "two", "three", "four", "five")):
        t.run("--no-session", "-p", word)
        seen[word] = answer_to_script(t, 2 * n + 2)
    check(seen["one"].startswith("so far\n\nThe script failed: TypeError") and "line 3" in seen["one"], f"{seen['one']!r}")
    check(seen["two"] == "nope.txt: no such file or directory", f"{seen['two']!r}")
    check(seen["three"] == "undefined,undefined,undefined,undefined", f"{seen['three']!r}")
    check(seen["four"] == "3out\n", f"{seen['four']!r}")
    check(len(seen["five"]) < 25000 and seen["five"].endswith("END") and "left out" in seen["five"], f"{len(seen['five'])}")


@test(new=True)
def codemode_asks(t):
    """Every command of a script is asked about like one of the model, and a no reaches the script."""
    t.model({"go": [script("""const a = await tools.bash("echo yes > a.txt").then(() => "ran", e => "refused");
const b = await tools.bash("echo no > b.txt").then(() => "ran", e => "refused");
return a + " " + b;"""), say("all done")]})
    v = t.start()
    v.send("go")
    v.wait("a.txt")
    check(not (t.project / "a.txt").exists(), "ran before it was allowed")
    v.key("y")
    t.until(lambda: (t.project / "a.txt").exists(), "the first command")
    v.wait("echo no")
    time.sleep(0.5)
    v.key("n")
    v.wait("all done")
    check(answer_to_script(t) == "ran refused", f"{answer_to_script(t)!r}")
    check(not (t.project / "b.txt").exists(), "ran although refused")


@test(new=True)
def codemode_stop(t):
    """Esc ends a script that computes for ever, and one whose commands are under way."""
    t.model({"spin": [script("for (;;) {}"), say("wrong")], "wait": [script("await Promise.all([1,2,3].map(n => tools.bash(`sleep 73.${n}`)))"), say("wrong")], "after": [say("still here")]})
    v = t.start("--auto")
    v.send("spin")
    t.request(1)
    time.sleep(0.5)
    v.key("Escape")
    v.wait("Interrupted")
    v.idle()
    v.send("wait")
    t.until(lambda: t.alive("sleep 73.3"), "the commands to run")
    v.key("Escape")
    t.until(lambda: not t.alive("sleep 73"), "the commands to end", 3)
    v.idle()
    v.send("after")
    v.wait("still here")


@test(new=True)
def codemode_store_and_off(t):
    """Values stay for the next script; --no-codemode takes the tool away."""
    t.model({"keep": [script("store('n', { a: [1, 2] })"), script("return load('n').a.length"), say("ok")], "plain": [say("ok")]})
    t.run("-p", "keep")
    check(answer_to_script(t, 3) == "2", f"{answer_to_script(t, 3)!r}")
    check("codemode" in tool_names(t.request(1)), "not offered")
    t.run("--no-codemode", "-p", "plain")
    check("codemode" not in tool_names(t.request(4)), "offered although turned off")
    check("codemode" not in whole(t.request(4)), "told of although turned off")


@test(new=True)
def quit_after_a_question(t):
    """/quit leaves at once: after a call was refused and the task stopped, while a question is open, and in the middle of a task."""
    t.model({
        "one": [bash("echo 1 > one.txt"), bash("echo 2 > two.txt"), say("fine")],
        "two": [bash("echo 3 > three.txt"), say("fine")],
    })
    v = t.start()
    v.send("one")
    v.wait("Run this?")
    v.key("n")
    v.wait("two.txt")
    v.key("Escape")
    v.idle()
    v.send("two")
    v.wait("three.txt")
    v.send("/quit")
    check(v.code(4) == 0, "vein did not end well")


@test(new=True)
def quit_while_reviewed(t):
    """/quit and Esc don't wait for a reviewer that takes its time, nor for a model that does."""
    settings(t, permission="review", reviewer="judge")
    t.model({"tidy": [bash("git clean -fdx"), say("fine")], "<call tool": [say("{}", delay=20000)], "think": [say("late", delay=20000)]})
    v = t.start()
    v.send("tidy")
    v.wait("reviews this call")
    v.key("Escape")
    v.wait("Interrupted", 3)
    v.idle(3)
    v.send("think")
    time.sleep(0.5)
    v.send("/quit")
    check(v.code(4) == 0, "vein did not end well")
