"""What vein could do before the parity work, and must still do."""

import json
import re
import signal
import subprocess
import os
import time

from bench import bash, call, calls, check, fail, roles, say, test, text_of, tool_names, whole


# --- one answer, without a screen


@test()
def print_mode(t):
    """-p prints the answer and nothing else."""
    t.model({"greet": [say("Hello there, wörld ✓")]})
    r = t.run("-p", "greet", "me")
    check(r.stdout == "Hello there, wörld ✓\n", f"stdout: {r.stdout!r}")
    check(r.stderr == "", f"stderr: {r.stderr!r}")
    q = t.request(1)
    check(roles(q) == ["system", "user"], f"roles: {roles(q)}")
    check(text_of(q["messages"][1]) == "greet me", f"prompt: {q['messages'][1]}")
    check(q["model"] == "test-model", f"model: {q['model']}")


@test()
def print_mode_stopped(t):
    """Ctrl-C, a kill and a closed terminal also end the command that -p is running."""
    signals = [signal.SIGINT, signal.SIGTERM, signal.SIGHUP]
    t.model({f"job {n}": [bash(f"sleep 71.{n}")] for n in signals})
    for n in signals:
        vein = subprocess.Popen([t.vein, "-p", f"job {n}"], cwd=t.project, env=t.env, stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        t.until(lambda: t.alive(f"sleep 71.{n}"), "the command to run")
        vein.send_signal(n)
        check(vein.wait(10) == 130, f"exit code {vein.returncode}")
        t.until(lambda: not t.alive(f"sleep 71.{n}"), "the command to end", 3)


@test()
def print_mode_ends_at_once(t):
    """-p leaves as soon as the answer is there, also where a closed terminal is ignored, as under nohup."""
    for ignored in (False, True):
        took = []
        for _ in range(5):
            start = time.monotonic()
            vein = subprocess.run([t.vein, "-p", "hi"], cwd=t.project, env=t.env, stdin=subprocess.DEVNULL, capture_output=True,
                                  preexec_fn=(lambda: signal.signal(signal.SIGHUP, signal.SIG_IGN)) if ignored else None)
            took.append(time.monotonic() - start)
            check(vein.returncode == 0 and vein.stdout, f"exit code {vein.returncode}, {vein.stderr!r}")
        # The watcher looks for itself only every half second.
        check(min(took) < 0.4, f"took {took}")


@test()
def piped_input(t):
    """What is piped in comes before the prompt."""
    t.run("-p", "explain", input="some piped text\n")
    prompt = text_of(t.request(1)["messages"][1])
    check(re.fullmatch(r"some piped text\s+explain", prompt), f"prompt: {prompt!r}")


@test()
def tools_work(t):
    """write, edit, read and bash do their work and answer the model."""
    t.model({"build": [
        call("write", path="sub/a.txt", content="one\ntwo\n"),
        call("edit", path="sub/a.txt", edits=[{"oldText": "two", "newText": "zwei ✓"}]),
        calls(call("read", path="sub/a.txt"), bash("echo out; echo err >&2; exit 3")),
        call("read", path="missing.txt"),
        say("built"),
    ]})
    r = t.run("-p", "build")
    check(r.stdout == "built\n", f"stdout: {r.stdout!r}")
    check((t.project / "sub/a.txt").read_text() == "one\nzwei ✓\n", "the file is not as it should be")
    messages = t.request(5)["messages"]
    read, ran, missing = [text_of(m) for m in messages if m["role"] == "tool"][2:]
    check("one\nzwei ✓" in read, f"read: {read!r}")
    check("out" in ran and "err" in ran and "3" in ran, f"bash: {ran!r}")
    check("missing.txt" in missing, f"reading a missing file: {missing!r}")
    check({"read", "bash", "edit", "write"} <= set(tool_names(t.request(1))), "a tool is not offered")


@test()
def broken_tool_calls(t):
    """A tool that does not exist and arguments that do not fit come back to the model as errors."""
    t.model({"confuse": [call("fly", where="up"), call("read", wrong=1), say("sorry")]})
    r = t.run("-p", "confuse")
    check(r.stdout == "sorry\n", f"stdout: {r.stdout!r}")
    results = [text_of(m) for m in t.request(3)["messages"] if m["role"] == "tool"]
    check(len(results) == 2 and all(results), f"results: {results}")


@test()
def json_mode(t):
    """--mode json prints one event per line."""
    t.model({"look": [bash("echo hi"), say("seen")]})
    r = t.run("-p", "--mode", "json", "look")
    events = [json.loads(line) for line in r.stdout.splitlines()]
    kinds = [e["type"] for e in events]
    for k in ("turn_start", "tool_start", "tool_end", "text_delta", "message_end"):
        check(k in kinds, f"no {k} event in {kinds}")
    end = next(e for e in events if e["type"] == "tool_end")
    check("hi" in end["result"] and end["isError"] is False, f"tool_end: {end}")
    check("".join(e["delta"] for e in events if e["type"] == "text_delta") == "seen", "the text is not whole")
    check(events[-1]["input"] > 0, "no token count")


@test()
def retries(t):
    """Server errors and dropped connections are tried again, and the reply shows once."""
    t.model({"shaky": [fail(500), fail(429), {"drop": "before"}, say("got through")]})
    r = t.run("-p", "shaky")
    check(r.stdout == "got through\n", f"stdout: {r.stdout!r}")
    check(len(t.requests()) == 4, f"{len(t.requests())} requests")
    check(all(roles(q) == ["system", "user"] for q in t.requests()), "a retry changed the conversation")


@test()
def retries_end(t):
    """A server that stays down is given up on, with its error."""
    t.model({"down": [fail(503, "closed for lunch")] * 12})
    r = t.run("-p", "down", code=1)
    check("closed for lunch" in r.stderr, f"stderr: {r.stderr!r}")
    check(2 <= len(t.requests()) <= 6, f"{len(t.requests())} requests")


@test()
def no_retry_when_refused(t):
    """A 400 is not tried again."""
    t.model({"odd": [fail(400, "no such thing"), say("wrong")]})
    r = t.run("-p", "odd", code=1)
    check("no such thing" in r.stderr, f"stderr: {r.stderr!r}")
    check(len(t.requests()) == 1, f"{len(t.requests())} requests")


@test()
def error_in_stream(t):
    """An error inside a stream that began well is reported."""
    t.model({"trip": [{"text": "so far", "streamError": "the GPU melted"}] * 4})
    r = t.run("-p", "trip", code=1)
    check("the GPU melted" in r.stderr, f"stderr: {r.stderr!r}")


@test()
def cut_reply_with_calls(t):
    """Tool calls in a reply cut off by the token limit are not run, nor kept without results."""
    t.model({
        "long one": [{"calls": [{"name": "bash", "args": '{"command":"touch ran'}], "text": "I will", "finish": "length"}],
        "go on": [say("fine")],
    })
    t.run("-p", "long one", code=1)
    check(not (t.project / "ran").exists(), "the cut call ran")
    t.run("-c", "-p", "go on")
    check(len(t.requests()) == 2, "no second request")


@test()
def context_files(t):
    """AGENTS.md of the config folder and the project go into the system prompt, the nearest last."""
    t.file("AGENTS.md", "Rule of the user: UUU", t.config)
    t.file("AGENTS.md", "Rule of the project: PPP")
    t.run("-p", "hello")
    system = text_of(t.request(1)["messages"][0])
    check(-1 < system.find("UUU") < system.find("PPP"), "the rules are not there, or in the wrong order")
    t.run("-p", "--no-context-files", "hello")
    check("PPP" not in whole(t.request(2)), "--no-context-files is ignored")


@test()
def options(t):
    """--system-prompt, --max-tokens, --legacy, --max-turns and --list-models."""
    t.run("-p", "--system-prompt", "Be a pirate.", "--max-tokens", "77", "ahoy")
    q = t.request(1)
    check("Be a pirate." in text_of(q["messages"][0]), "the system prompt is not used")
    check(q.get("max_completion_tokens") == 77 and "stream_options" in q, f"fields: {list(q)}")
    t.run("-p", "--legacy", "--max-tokens", "77", "ahoy")
    q = t.request(2)
    check(q.get("max_tokens") == 77 and "stream_options" not in q, f"fields with --legacy: {list(q)}")
    t.model({"loop": [bash("true")] * 9}, models=["alpha", "beta"])
    t.run("-p", "--max-turns", "2", "loop", code=1)
    check(len(t.requests()) == 4, f"{len(t.requests()) - 2} calls with --max-turns 2")
    check(t.run("--list-models").stdout.split() == ["alpha", "beta"], "--list-models")


@test()
def wrong_usage(t):
    """Mistakes on the command line are told, with exit code 2."""
    check("--bogus" in t.run("--bogus", code=2).stderr, "the unknown option is not named")
    t.run("-p", code=2)
    t.run("-p", "hello", env={"VEIN_MODEL": ""}, code=2)
    t.run("--mode", "xml", "-p", "hello", code=2)
    check(t.requests() == [], "a request was sent")


@test()
def continue_session(t):
    """-c carries on the folder's last session, with its tool calls; --no-session keeps nothing."""
    t.model({"first": [bash("echo from-tool"), say("one done")], "second": [say("two done")]})
    t.run("-p", "first")
    t.run("-c", "-p", "second")
    q = t.request(3)
    check(roles(q) == ["system", "user", "assistant", "tool", "assistant", "user"], f"roles: {roles(q)}")
    check("from-tool" in whole(q) and "one done" in whole(q), "the earlier turn is not whole")
    before = sorted(t.config.rglob("*.jsonl"))
    t.run("-p", "--no-session", "second")
    check(sorted(t.config.rglob("*.jsonl")) == before, "--no-session wrote a session")
    check(roles(t.request(4)) == ["system", "user"], "a new run carries an old session")


@test()
def session_after_crash(t):
    """A session that ends in the middle of a line, or of a tool call, still opens."""
    t.model({"first": [bash("echo x; kill -9 $PPID; sleep 1"), say("never")], "second": [say("recovered")]})
    t.run("-p", "first", code=-9)
    saved = next(t.config.rglob("*.jsonl"))
    with open(saved, "a") as f:
        f.write('{"type":"message","id":"m9","mess')
    r = t.run("-c", "-p", "second")
    check(r.stdout == "recovered\n", f"stdout: {r.stdout!r}")
    r = t.run("-c", "-p", "second")
    check(whole(t.request(3)).count("recovered") == 1, "what came after the torn line is lost")


@test()
def plain_mode(t):
    """--plain chats line by line and never asks."""
    t.model({"one": [bash("echo made > made.txt"), say("first answer")], "two": [say("second answer")]})
    v = t.start("--plain", ready=False)
    v.wait("^> *$|\n> *\n")
    v.type("one")
    v.key("Enter")
    v.wait("first answer")
    check((t.project / "made.txt").exists(), "the command did not run")
    v.type("two")
    v.key("Enter")
    v.wait("second answer")
    check(roles(t.request(3))[-2:] == ["assistant", "user"], "the second prompt lost the first")
    v.type("/exit")
    v.key("Enter")
    check(v.code() == 0, f"exit code {v.code()}")


# --- the screen


@test()
def streaming(t):
    """The reply shows while it arrives."""
    t.model({"count": [{"chunks": ["alpha ", "beta ", "gamma ", "omega"], "every": 700}]})
    v = t.start()
    v.send("count")
    v.wait("alpha")
    check("omega" not in v.screen(), "the reply only shows when it is whole")
    v.wait("alpha beta gamma omega")
    v.idle()
    v.quit()


@test()
def confirm_yes_and_no(t):
    """Commands ask first: y runs one, n does not and tells the model. The next one asks again."""
    t.model({"work": [bash("touch yes.txt"), bash("touch no.txt"), say("all done")]})
    v = t.start()
    v.send("work")
    v.wait("run this")
    check(not (t.project / "yes.txt").exists(), "the command ran before the answer")
    v.key("y")
    t.request(2)
    v.wait("no\\.txt")
    v.wait("run this")
    v.key("n")
    v.wait("all done")
    check((t.project / "yes.txt").exists() and not (t.project / "no.txt").exists(), "the answers were not followed")
    check(re.search("not allow|denied|declin|refus", text_of(t.request(3)["messages"][-1])), "the model is not told")


@test()
def confirm_always(t):
    """a runs this command and later ones without asking again."""
    t.model({"work": [bash("touch 1.txt"), bash("touch 2.txt"), say("all done")]})
    v = t.start()
    v.send("work")
    v.wait("run this")
    v.key("a")
    v.wait("all done")
    check((t.project / "2.txt").exists(), "the second command did not run")


@test()
def confirm_escape(t):
    """Esc at the question stops the task; the next prompt is still a valid conversation."""
    t.model({"work": [bash("touch 1.txt"), say("wrong")], "again": [say("back on track")]})
    v = t.start()
    v.send("work")
    v.wait("run this")
    v.key("Escape")
    v.idle()
    check(not (t.project / "1.txt").exists(), "the command ran")
    v.send("again")
    v.wait("back on track")
    check(len(t.requests()) == 2, f"{len(t.requests())} requests")
    check(roles(t.request(2)) == ["system", "user", "assistant", "tool", "user"], f"roles: {roles(t.request(2))}")


@test()
def files_ask_only_outside(t):
    """Writing inside the folder does not ask; outside it does."""
    outside = t.root / "outside.txt"
    t.model({"work": [call("write", path="in.txt", content="x"), call("write", path=str(outside), content="x"), say("all done")]})
    v = t.start()
    v.send("work")
    v.wait("run this")
    check((t.project / "in.txt").exists(), "writing inside the folder asked")
    check(not outside.exists(), "it wrote outside before the answer")
    v.key("n")
    v.wait("all done")
    check(not outside.exists(), "it wrote outside after a no")


@test()
def auto_mode(t):
    """--auto never asks, and /auto switches it."""
    t.model({"one": [bash("touch 1.txt"), say("first done")], "two": [bash("touch 2.txt"), say("second done")]})
    v = t.start("--auto")
    v.send("one")
    v.wait("first done")
    check((t.project / "1.txt").exists(), "the command did not run")
    v.idle()
    v.send("/auto")
    v.wait("ask first")
    v.send("two")
    v.wait("run this")
    v.key("y")
    v.wait("second done")


@test()
def escape_kills_command(t):
    """Esc ends a running command with everything it started, and keeps what it wrote."""
    t.model({"work": [bash("echo so-far; sleep 3001 & (sleep 3002; true) & sleep 3003"), say("wrong")], "again": [say("back on track")]})
    v = t.start("--auto")
    v.send("work")
    t.until(lambda: len(t.alive("sleep 300")) >= 3, "the command to run")
    v.key("Escape")
    t.until(lambda: not t.alive("sleep 300"), "the command and its children to end", 5)
    v.idle()
    v.send("again")
    v.wait("back on track")
    result = text_of(t.request(2)["messages"][3])
    check("so-far" in result and re.search("interrupt|stop|cancel", result, re.I), f"the result: {result!r}")


@test()
def escape_stops_reply(t):
    """Esc hangs up on a streaming reply and keeps what was said."""
    t.model({"talk": [{"chunks": [f"word{i} " for i in range(200)], "every": 100}], "again": [say("back on track")]})
    v = t.start()
    v.send("talk")
    v.wait("word3")
    v.key("Escape")
    v.idle(5)
    t.until(lambda: any(e.get("event") == "end" and not e["complete"] for e in t.entries()), "the connection to close", 5)
    v.send("again")
    v.wait("back on track")
    check("word3" in whole(t.request(2)) and "word199" not in whole(t.request(2)), "the partial reply is not kept")


@test()
def new_and_resume(t):
    """/new starts afresh; /resume lists earlier sessions and goes back to one."""
    t.model({"apples": [bash("echo from-tool"), say("about apples")], "pears": [say("about pears")], "plums": [say("about plums")]})
    v = t.start("--auto")
    v.send("apples")
    v.wait("about apples")
    v.idle()
    v.send("/new")
    v.gone("about apples")
    v.send("pears")
    v.wait("about pears")
    check(roles(t.request(3)) == ["system", "user"], "/new kept the old conversation")
    v.idle()
    v.send("/resume")
    v.wait("resume")
    v.wait("apples")
    v.type("apples")
    v.gone("pears *│")
    v.key("Enter")
    v.wait("about apples")
    v.send("plums")
    v.wait("about plums")
    q = t.request(4)
    check("from-tool" in whole(q) and "pears" not in whole(q), "/resume did not bring back that session")


@test()
def continue_on_screen(t):
    """-c shows the earlier conversation again."""
    t.model({"apples": [bash("echo from-tool"), say("about apples")], "pears": [say("about pears")]})
    t.run("-p", "apples")
    v = t.start("-c")
    v.wait("about apples")
    check("from-tool" in v.screen(), "the tool call is not shown again")
    v.send("pears")
    v.wait("about pears")
    check("about apples" in whole(t.request(3)), "the model did not get the conversation")


@test()
def choose_model(t):
    """/model NAME switches; /model alone lists what the server has."""
    t.model({}, models=["alpha", "beta"])
    v = t.start()
    v.send("/model gamma")
    v.wait("gamma")
    v.send("one")
    check(t.request(1)["model"] == "gamma", "/model NAME is not used")
    v.wait("you said: one")
    v.idle()
    v.send("/model ")
    v.wait("alpha")
    v.type("bet")
    v.gone("alpha")
    v.key("Enter")
    v.gone("filter")
    v.send("two")
    check(t.request(2)["model"] == "beta", "the chosen model is not used")


@test()
def ctrl_c_ladder(t):
    """Ctrl-C stops the task, then clears the input, then leaves when pressed twice."""
    t.model({"work": [bash("sleep 3001"), say("wrong")]})
    v = t.start("--auto")
    v.send("work")
    t.until(lambda: t.alive("sleep 3001"), "the command to run")
    v.key("C-c")
    v.idle()
    t.until(lambda: not t.alive("sleep 3001"), "the command to end", 5)
    v.type("half a thought")
    v.wait("half a thought")
    v.key("C-c")
    v.gone("half a thought")
    v.key("C-c")
    v.wait("again leaves")
    v.key("C-c")
    check(v.code() == 0, f"exit code {v.code()}")
    v.restored()


@test()
def terminal_restored(t):
    """After /quit the terminal is as it was, and nothing is left running."""
    v = t.start()
    check(v.flag("alternate_on") == "1", "vein does not use the alternate screen")
    v.quit()
    v.restored()
    check(not t.alive(t.vein), "vein still runs")


@test()
def terminal_restored_on_sigterm(t):
    """The same when vein is told to end from outside."""
    v = t.start()
    os.kill(v.pid(), signal.SIGTERM)
    v.code()
    v.restored()


@test()
def multiline_and_history(t):
    """Shift-Enter and Ctrl-J start a new line, and Up brings back the last prompt."""
    v = t.start()
    v.type("line one")
    v.raw("\x1b[13;2u")  # as a terminal with the kitty keyboard protocol sends them
    v.type("line two")
    v.raw("\x1b[106;5u")
    v.send("line three")
    prompt = text_of(t.request(1)["messages"][-1])
    check(prompt == "line one\nline two\nline three", f"the prompt lost its shape: {prompt!r}")
    v.wait("you said")
    v.idle()
    v.send("short")
    t.request(2)
    v.idle()
    v.key("Up")
    t.until(lambda: "short" in v.input(), "the last prompt in the input box")


@test()
def bracketed_paste(t):
    """A paste of several lines waits in the input instead of being sent."""
    v = t.start()
    v.paste("def f():\n    return 'é'\n")
    t.until(lambda: "return" in v.input(), "the paste in the input box")
    time.sleep(0.3)
    check(t.requests() == [], "the paste was sent by itself")
    v.key("Enter")
    check(text_of(t.request(1)["messages"][-1]) == "def f():\n    return 'é'", "the paste was changed")


@test()
def hostile_output(t):
    """Escape sequences in output and replies do not reach the terminal."""
    evil = "\\033[2J\\033]0;OWNED\\007\\033[?1049l\\033[31mred"
    t.model({"work": [bash(f"printf '{evil} visible-tail'"), say("reply \x1b[2J\x1b]0;OWNED\x07 safe-tail")]})
    v = t.start("--auto")
    v.send("work")
    v.wait("safe-tail")
    v.wait("visible-tail")
    check(v.flag("alternate_on") == "1", "the output left the alternate screen")
    check("OWNED" not in v.flag("pane_title"), "the output changed the title")


@test()
def long_output_scrolls(t):
    """Page Up reaches earlier text, Page Down returns, and the screen survives a resize."""
    t.model({"many": [say("\n\n".join(f"row-{i}." for i in range(1, 81)))]})
    v = t.start()
    v.send("many")
    v.wait("row-80\\.")
    v.idle()
    for _ in range(12):
        v.key("PageUp")
    v.wait("row-1\\.")
    v.gone("row-80\\.")
    v.resize(60, 20)
    v.wait("╰")
    for _ in range(20):
        v.key("PageDown")
    v.wait("row-80\\.")
    v.quit()
    v.restored()


@test()
def prompt_while_answering(t):
    """A prompt sent while the reply streams reaches the model next, once."""
    t.model({"talk": [{"chunks": ["some ", "slow ", "words ", "end-of-talk"], "every": 500}], "again": [say("back on track")]})
    v = t.start()
    v.send("talk")
    v.wait("some")
    v.send("again")
    v.wait("back on track")
    q = t.request(2)
    check(roles(q) == ["system", "user", "assistant", "user"], f"roles: {roles(q)}")
    check("end-of-talk" in whole(q), "the reply was cut short")
    v.idle()
    check(len(t.requests()) == 2, f"{len(t.requests())} requests")
