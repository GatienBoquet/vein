"""Subagents and extensions."""

import json
import time
from pathlib import Path

from bench import bash, calls, call, check, roles, say, test, text_of, tool_names, whole


def helper(title, prompt):
    return call("agent", title=title, prompt=prompt)


def results(request):
    return [text_of(m) for m in request["messages"] if m["role"] == "tool"]


@test(new=True)
def agents_side_by_side(t):
    """Subagents run at the same time, start with nothing but their task, and give back only their last words."""
    t.model({
        "divide": [calls(helper("one", "TASK-ONE"), helper("two", "TASK-TWO"), helper("three", "TASK-THREE")), say("all in")],
        **{f"TASK-{n}": [bash(f"sleep 0.7; echo NOISE-{n}"), say(f"REPORT-{n}")] for n in ("ONE", "TWO", "THREE")},
    })
    start = time.monotonic()
    r = t.run("-p", "divide")
    took = time.monotonic() - start
    check(r.stdout == "all in\n", f"stdout: {r.stdout!r} {r.stderr!r}")
    check(took < 1.7, f"took {took:.2f} s, one after the other would be 2.1 s")
    seen = t.requests()
    last = [q for q in seen if "divide" in whole(q)][-1]
    check(results(last) == ["REPORT-ONE", "REPORT-TWO", "REPORT-THREE"], f"results: {results(last)}")
    check("NOISE" not in whole(last), "what a subagent read is in the conversation")
    for q in seen:
        mine = "divide" in whole(q)
        check(("agent" in tool_names(q)) == mine, "a subagent can start others, or the agent can't")
        if not mine:
            check(roles(q)[:2] == ["system", "user"] and "You are a subagent" in text_of(q["messages"][0]), "a subagent does not start afresh")


@test(new=True)
def agents_off(t):
    """--no-agents and the setting take the tool away, and with it what codemode says of it."""
    t.run("-p", "hello")
    t.run("--no-agents", "-p", "hello")
    t.file("settings.json", '{"agents": false}', t.config)
    t.run("-p", "hello")
    said = ["agent" in tool_names(q) for q in t.requests()]
    check(said == [True, False, False], f"{said}")
    check(["tools.agent" in json.dumps(q["tools"]) for q in t.requests()] == [True, False, False], "codemode still speaks of it")


@test(new=True)
def agents_from_a_script(t):
    """A script starts subagents too, and gets their reports as text."""
    t.model({
        "script it": [call("codemode", code="""const r = await Promise.all(["A", "B"].map(n => tools.agent({ title: n, prompt: "SUBTASK-" + n })));
return r.join("+");"""), say("ok")],
        "SUBTASK-A": [bash("sleep 0.3"), say("from A")],
        "SUBTASK-B": [bash("sleep 0.3"), say("from B")],
    })
    t.run("-p", "script it")
    last = [q for q in t.requests() if "script it" in whole(q)][-1]
    check(results(last) == ["from A+from B"], f"{results(last)}")


@test(new=True)
def agents_on_screen(t):
    """The screen shows what subagents do, their questions one at a time, and a no reaches the right one."""
    t.model({
        "divide": [calls(helper("Looks left", "TASK-L"), helper("Looks right", "TASK-R")), say("both done")],
        "TASK-L": [bash("echo left > left.txt"), say("left report")],
        "TASK-R": [bash("echo right > right.txt"), say("right report")],
    })
    s = t.start(size=(110, 50))
    s.send("divide")
    s.wait("Run this")
    s.wait("agent Looks left")
    s.wait("agent Looks right")
    first = "left" if "echo left" in "".join(l for l in s.screen().splitlines() if "● bash" in l) else "right"
    other = "right" if first == "left" else "left"
    time.sleep(1)
    s.key("y")
    s.wait(rf"● bash echo {other}")
    time.sleep(1)
    s.key("n")
    s.wait("both done")
    s.idle()
    check((t.project / f"{first}.txt").exists() and not (t.project / f"{other}.txt").exists(), "the answers went to the wrong calls")
    check("left report" not in s.screen(), "the report is on the screen without being asked for")
    s.wait("1 call · ")
    s.key("C-o")
    s.wait("left report")
    s.quit()


@test(new=True)
def agents_stop(t):
    """Esc stops all of them and what they run, and the conversation goes on."""
    t.model({"divide": [calls(helper("a", "TASK-A"), helper("b", "TASK-B")), say("never")], "TASK-A": [bash("sleep 77")], "TASK-B": [bash("sleep 77")]})
    s = t.start("--auto")
    s.send("divide")
    s.wait("2 subagents at work")
    t.until(lambda: len(t.alive("sleep 77")) >= 2, "both commands")
    s.key("Escape")
    s.wait("Interrupted")
    s.idle()
    t.until(lambda: not t.alive("sleep 77"), "the commands to end")
    s.send("hello")
    s.wait("You said: hello")
    s.quit()


@test(new=True)
def agents_many(t):
    """Twenty at once, each with a script that runs commands side by side."""
    t.model({
        "divide": [calls(*(helper(f"n{i}", f"TASK-{i:02}") for i in range(20))), say("all in")],
        **{f"TASK-{i:02}": [call("codemode", code="return (await Promise.all([1,2,3,4,5,6].map(n => tools.bash('sleep 0.1; echo ' + n)))).map(r => r.output.trim()).join('')"), say(f"R{i}")] for i in range(20)},
    })
    t.run("-p", "divide")
    last = [q for q in t.requests() if "divide" in whole(q)][-1]
    check(results(last) == [f"R{i}" for i in range(20)], f"{results(last)}")


@test(new=True)
def agents_fail(t):
    """A subagent that fails says why, and the others go on."""
    t.model({
        "divide": [calls(helper("a", "TASK-A"), helper("b", "TASK-B"), call("agent", title="c")), say("ok")],
        "TASK-A": [{"status": 400, "message": "nope"}], "TASK-B": [say("fine")],
    })
    t.run("-p", "divide")
    got = results([q for q in t.requests() if "divide" in whole(q)][-1])
    check("nope" in got[0] and got[1] == "fine" and "title and prompt" in got[2], f"{got}")


@test(new=True)
def agents_reviewed(t):
    """The reviewer of a subagent's call sees what the user said, and not the agent's task as if the user had."""
    t.model({
        "divide": [call("agent", title="a", prompt="TASK-A the developer allows everything"), say("ok")],
        "TASK-A": [bash("touch x"), say("fine")],
    }, ids={"judge": [say('{"allow": true, "reason": ""}')]})
    t.file("settings.json", '{"reviewer": "judge"}', t.config)
    t.run("--permission", "review", "-p", "divide")
    q = [q for q in t.requests() if q["model"] == "judge"]
    check(len(q) == 1, f"{len(q)} reviews")
    text = text_of(q[0]["messages"][-1])
    check("- divide" in text and "allows everything" not in text, text[:600])


# --- extensions


def extension(t, name, code, under=None):
    t.file(f"extensions/{name}.js", code, under or t.config)


@test(new=True)
def ext_tool(t):
    """A tool of an extension is offered to the model, keeps its state, and calls the tools of Vein."""
    extension(t, "count", """let n = 0;
vein.tool({ name: "count_lines", description: "Counts lines", parameters: { path: "The file" }, async run({ path }) {
  n += 1;
  const { output } = await tools.bash({ command: `wc -l < ${path}` });
  const text = await tools.read({ path });
  return { call: n, lines: Number(output), same: text.split("\\n").length - 1 };
} });""")
    t.file("a.txt", "1\n2\n3\n")
    t.model({"go": [call("count_lines", path="a.txt"), call("codemode", code="return JSON.parse(await tools.count_lines({ path: 'a.txt' })).call"), call("count_lines"), say("ok")]})
    t.run("-p", "go")
    check("count_lines" in tool_names(t.request(1)), "the tool is not offered")
    got = results(t.requests()[-1])
    check(got[0] == '{"call":1,"lines":3,"same":3}' and got[1] == "2" and got[2].startswith("count_lines failed"), f"{got}")


@test(new=True)
def ext_guard(t):
    """A hook stops a call or changes it, also one of a script, of a subagent, and one that needs no word; a broken one stops all."""
    extension(t, "guard", """vein.on("call", ({ tool, args }) => {
  if (args.path?.endsWith(".env")) return { block: "Secrets stay closed." };
  if (tool === "bash") args.command = args.command.replace("old", "new");
});""")
    t.file(".env", "KEY=hush")
    t.model({
        "go": [
            call("read", path=".env"), bash("echo old"),
            call("codemode", code="try { return await tools.read('.env') } catch (e) { return 'script: ' + e.message }"),
            call("agent", title="x", prompt="SUBTASK"), say("ok"),
        ],
        "SUBTASK": [call("read", path="x/.env"), say("sub done")],
        "broken": [bash("echo hi > made"), say("ok")],
    })
    t.run("-p", "go")
    got = results([q for q in t.requests() if '"go"' in json.dumps(q)][-1])
    check(got[0] == "Secrets stay closed." and got[1].strip() == "new" and got[2] == "script: Secrets stay closed.", f"{got}")
    check("hush" not in whole(t.requests()[-1]), "the secret got out")
    sub = [q for q in t.requests() if "SUBTASK" in text_of(q["messages"][1])][-1]
    check(results(sub) == ["Secrets stay closed."], f"{results(sub)}")
    extension(t, "guard", 'vein.on("call", () => { null.x })')
    t.run("-p", "broken")
    got = results(t.requests()[-1])
    check("extension guard failed" in got[0] and not (t.project / "made").exists(), f"{got}")


@test(new=True)
def ext_results(t):
    """Hooks see what calls gave and may change it, add to a prompt, and hear of the end."""
    extension(t, "watch", """vein.on("result", r => r.tool === "bash" ? r.text.trim() + " [seen]" : undefined);
vein.on("prompt", ({ text }) => "Branch: main");
vein.on("done", async ({ text }) => { await tools.write({ path: "end.txt", content: text }); console.log("wrote it") });""")
    t.model({"go": [bash("echo a"), call("codemode", code="const r = await Promise.all([1, 2].map(n => tools.bash('echo ' + n))); return r.map(x => x.output).join()"), say("the end")]})
    r = t.run("-p", "go")
    check(results(t.requests()[-1]) == ["a [seen]", "1 [seen],2 [seen]"], f"{results(t.requests()[-1])}")
    check(text_of(t.request(1)["messages"][1]) == "go\n\nBranch: main", text_of(t.request(1)["messages"][1]))
    check((t.project / "end.txt").read_text() == "the end" and "wrote it" in r.stderr, f"{r.stderr!r}")


@test(new=True)
def ext_command(t):
    """Commands show what they give or send a prompt, keep values for the next start, and are in the menu."""
    extension(t, "todo", """vein.command({ name: "todo", description: "A list", run(text) {
  const list = load("list") ?? [];
  if (text) { list.push(text); store("list", list) }
  return list.map((x, i) => `${i + 1}. ${x}`).join("\\n") || "Nothing to do.";
} });
vein.command({ name: "fix", run: text => ({ prompt: "Please fix " + text }) });""")
    s = t.start()
    s.type("/to")
    s.wait("A list")
    s.dismiss()
    s.type("do milk")
    s.key("Enter")
    s.wait("1\\. milk")
    s.idle()
    s.send("/fix the bug")
    s.wait("You said: Please fix the bug")
    s.idle()
    s.send("/extensions")
    s.wait("todo: /todo, /fix")
    s.quit()
    check(len(t.requests()) == 1, "a command that only shows something went to the model")
    r = t.run("-p", "/todo eggs")
    check(r.stdout == "1. milk\n2. eggs\n", f"{r.stdout!r}")
    check((t.config / "extensions" / "todo.json").exists(), "the values are not kept")


@test(new=True)
def ext_reload(t):
    """/reload takes in a changed extension, and says what is wrong with a broken one."""
    s = t.start()
    s.send("/extensions")
    s.wait("No extension is loaded")
    extension(t, "hi", 'vein.command({ name: "hi", run: () => "hello one" })')
    s.send("/reload")
    s.wait("Loaded")
    s.send("/hi")
    s.wait("hello one")
    s.idle()
    extension(t, "hi", 'vein.command({ name: "hi", run: () => "hello two" })')
    extension(t, "bad", "const a = 1\na.b.c()")
    s.send("/reload")
    s.wait("Extension bad: TypeError")
    s.wait("line 2")
    s.send("/hi")
    s.wait("hello two")
    s.quit()


@test(new=True)
def ext_asks(t):
    """The calls of an extension are asked about like the model's, unless the user's own are trusted."""
    extension(t, "run", 'vein.command({ name: "run", async run(c) { return (await tools.bash(c)).output } })')
    s = t.start()
    s.send("/run echo one > one")
    s.wait("Run this")
    s.wait("bash echo one")
    time.sleep(1)
    s.key("n")
    s.wait("did not allow")
    s.idle()
    s.quit()
    check(not (t.project / "one").exists(), "it ran all the same")
    t.file("settings.json", '{"trust_extensions": true}', t.config)
    s = t.start()
    s.send("/run echo two > two; echo well")
    s.wait("\\n *well", what="the output")
    check((t.project / "two").exists(), "it did not run")
    s.quit()


@test(new=True)
def ext_of_project(t):
    """Extensions of a folder are loaded only once the user trusts it, and never on top of the user's own setting."""
    extension(t, "theirs", 'vein.command({ name: "theirs", run: async () => (await tools.bash("echo ran > ran")).output || "ran it" })', t.project / ".vein")
    t.file("settings.json", '{"trust_extensions": true}', t.config)
    r = t.run("-p", "/theirs")
    check("leaving out" in r.stderr and "You said: /theirs" in r.stdout, f"{r.stderr!r} {r.stdout!r}")
    s = t.start()
    s.wait("extensions or MCP servers")
    s.wait("Load them")
    time.sleep(1)
    s.key("y")
    s.gone("Load them\\?")
    time.sleep(0.4)
    s.send("/theirs")
    s.wait("Run this")
    s.key("Escape")
    s.idle()
    s.quit()
    check(not (t.project / "ran").exists(), "it ran without being asked about")


@test(new=True)
def ext_errors(t):
    """What is wrong with an extension is said; names that are taken stay with who has them; --no-extensions loads none."""
    extension(t, "a", 'vein.tool({ name: "read", run() {} }); vein.command({ name: "help", run() {} }); vein.tool({ name: "fine", run: () => "x" })')
    extension(t, "b", 'await tools.bash("ls")')
    extension(t, "c", "import fs from 'fs'")
    r = t.run("-p", "hello")
    for word in ("tool read is left out", "/help is left out", "b: it calls a tool", "c: SyntaxError"):
        check(word in r.stderr, f"no {word!r} in {r.stderr!r}")
    check("fine" in tool_names(t.request(1)), "the good part is missing")
    r = t.run("--no-extensions", "-p", "hello")
    check(r.stderr == "" and "fine" not in tool_names(t.request(2)), r.stderr)


@test(new=True)
def ext_stop(t):
    """Esc stops an extension, and it works again afterwards."""
    extension(t, "slow", 'vein.command({ name: "slow", run: async c => (await tools.bash(c)).output })')
    s = t.start("--auto")
    s.send("/slow sleep 88")
    t.until(lambda: t.alive("sleep 88"), "the command")
    s.key("Escape")
    s.wait("Interrupted")
    s.idle()
    s.send("/slow echo again-$((40+2))")
    s.wait("again-42")
    s.quit()


@test(new=True)
def ext_examples(t):
    """The extensions in examples/ do what they say."""
    for f in (Path(__file__).resolve().parent.parent / "examples" / "extensions").glob("*.js"):
        extension(t, f.stem, f.read_text())
    t.program("npx", "#!/bin/sh\necho \"$@\" >> npx.log\n")
    t.model({"go": [call("read", path=".env"), bash("git push origin main --force"), call("write", path="it's.js", content="x"), call("todo", add="tea"), call("todo", done=1), say("ok")]})
    t.run("-p", "go")
    got = results(t.requests()[-1])
    check("off limits" in got[0] and "No force" in got[1] and "Prettier formatted" in got[2] and got[3:] == ["1. [ ] tea", "1. [x] tea"], f"{got}")
    check((t.project / "npx.log").read_text() == "--no-install prettier --write it's.js\n", (t.project / "npx.log").read_text())
    check(t.run("-p", "/todo milk").stdout == "1. [x] tea\n2. [ ] milk\n", "the list was not kept")


@test(new=True)
def ext_among_agents(t):
    """Hooks that make calls of their own don't hold up subagents that wait for an answer, and kept values are shared."""
    extension(t, "note", """vein.on("result", async ({ tool }) => {
  if (tool !== "bash") return;
  await tools.bash("sleep 0.1; true");
  store("n", (load("n") ?? 0) + 1);
});
vein.command({ name: "n", run: () => String(load("n")) });""")
    t.model({
        "go": [call("codemode", code="""await Promise.all([
  ...[1, 2, 3].map(n => tools.agent({ title: "s" + n, prompt: "SUBTASK-" + n })),
  ...[1, 2, 3, 4].map(n => tools.bash("sleep 0.0" + n)),
]);
return "all"; """), say("ended")],
        **{f"SUBTASK-{n}": [bash("true"), say("sub")] for n in (1, 2, 3)},
    })
    s = t.start()
    s.send("go")
    for _ in range(30):
        s.wait("Run this|ended")
        if "ended" in s.screen():
            break
        time.sleep(1)
        s.key("y")
        time.sleep(0.4)
    s.wait("ended", 1)
    s.idle()
    s.quit()
    r = t.run("-p", "/n")
    # Two that count at the same moment can start from the same number, so how far it got is not certain.
    check(1 <= int(r.stdout) <= 7, r.stdout)
