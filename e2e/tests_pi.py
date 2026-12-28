"""What the tests of pi showed: replies that break off, waits, paths, links and sessions."""

import json
import os
import time

from bench import bash, call, check, fail, roles, say, test, text_of


def results(request):
    return [text_of(m) for m in request["messages"] if m["role"] == "tool"]


@test(new=True)
def broken_off(t):
    """A reply that breaks off in the middle is asked for again, and only the whole one stays."""
    whole_one = say("the whole answer")
    t.model({"shaky": [{"text": "half an ans", "drop": "during"}, {"text": "half", "streamError": "overloaded"}, {"text": "", "finish": "error"}, whole_one]})
    r = t.run("-p", "shaky")
    check(r.stdout == "the whole answer\n", f"stdout: {r.stdout!r}")
    check(len(t.requests()) == 4, f"{len(t.requests())} requests")
    check(all(roles(q) == ["system", "user"] for q in t.requests()), "a broken reply stayed in the conversation")


@test(new=True)
def broken_off_on_screen(t):
    """On the screen the half reply gives way to the whole one."""
    t.model({"shaky": [{"text": "alpha beta gam", "drop": "during"}, say("alpha beta gamma delta")]})
    s = t.start()
    s.send("shaky")
    s.wait("gamma delta")
    s.idle()
    check(s.screen().count("alpha") == 1, s.screen())
    s.quit()


@test(new=True)
def waits_as_told(t):
    """A server that names a time is given it, unless it is too long to sit through."""
    t.model({"soon": [{**fail(429, "slow down"), "wait": 3}, say("ok")], "late": [{**fail(429, "slow down"), "wait": 900}, say("ok")]})
    at = time.monotonic()
    check(t.run("-p", "soon").stdout == "ok\n", "no answer")
    check(2.9 < time.monotonic() - at < 9, f"waited {time.monotonic() - at:.1f} s")
    r = t.run("-p", "late", code=1)
    check("15 min" in r.stderr, r.stderr)


@test(new=True)
def spent(t):
    """An account without money is not asked again and again."""
    t.model({"poor": [fail(429, "You exceeded your current quota, please check your plan and billing details."), say("wrong")]})
    r = t.run("-p", "poor", code=1)
    check("quota" in r.stderr and len(t.requests()) == 1, r.stderr)


@test(new=True)
def bad_arguments(t):
    """Arguments that are not JSON come back as an error, and the server never sees them again."""
    t.model({"go": [{"calls": [{"name": "read", "args": '{"path": "x'}]}, say("sorry")]})
    check(t.run("-p", "go").stdout == "sorry\n", "no answer")
    last = t.requests()[-1]
    asked = [c for m in last["messages"] for c in m.get("tool_calls") or []]
    check(json.loads(asked[0]["function"]["arguments"]) == {}, f"{asked}")
    check("not valid" in results(last)[0], f"{results(last)}")


@test(new=True)
def paths(t):
    """Paths as people and models write them, and changes through links."""
    home = t.env["HOME"]
    os.makedirs(home, exist_ok=True)
    (t.project / "real.txt").write_text("old\n")
    (t.project / "link.txt").symlink_to("real.txt")
    (t.project / "run.sh").write_text("#!/bin/sh\necho 1\n")
    (t.project / "run.sh").chmod(0o755)
    (t.project / "Shot 1.00\u202fPM.txt").write_text("shot\n")
    t.model({"go": [
        call("write", path="~/made.txt", content="home\n"), call("read", path="~/made.txt"), call("read", path=f"file://{t.project}/real.txt"),
        call("read", path="Shot 1.00 PM.txt"), call("edit", path="link.txt", edits=[{"oldText": "old", "newText": "new"}]),
        call("edit", path="run.sh", edits=json.dumps([{"oldText": "echo 1", "newText": "echo 2"}])), call("read", path="real.txt", offset="1", limit="1"), say("ok"),
    ]})
    t.run("-p", "go")
    got = results(t.requests()[-1])
    check(got[1:4] == ["home\n", "old\n", "shot\n"] and got[6] == "new\n", f"{got}")
    check(os.path.isfile(home + "/made.txt") and not (t.project / "~").exists(), "~ was taken for a name")
    check((t.project / "link.txt").is_symlink() and (t.project / "real.txt").read_text() == "new\n", "the link was replaced")
    check((t.project / "run.sh").stat().st_mode & 0o777 == 0o755, "the rights were lost")
    umask = os.umask(0)
    os.umask(umask)
    check(os.stat(home + "/made.txt").st_mode & 0o777 == 0o666 & ~umask, "a new file has odd rights")


@test(new=True)
def goes_on_with_the_last(t):
    """-c goes on where something was said last, not with a start that nobody used."""
    t.model({"first": [say("one")], "second": [say("two")], "third": [say("three")]})
    t.run("-p", "first")
    s = t.start()
    s.quit()
    t.run("-c", "-p", "second")
    check(roles(t.requests()[-1]) == ["system", "user", "assistant", "user"], f"{roles(t.requests()[-1])}")


@test(new=True)
def chatty_background(t):
    """A command that leaves something noisy running still ends."""
    t.model({"go": [bash("(while true; do echo tick; sleep 0.01; done) & echo pid $!; sleep 0.1; exit 4"), say("ok")]})
    at = time.monotonic()
    t.run("-p", "go")
    check(time.monotonic() - at < 8, "it hung")
    got = results(t.requests()[-1])[0]
    check("[Exit code 4]" in got, got[-200:])
    os.kill(int(got.split("pid ")[1].split()[0]), 9)


@test(new=True)
def cut_and_paste_keys(t):
    """Keys of the shell cut, paste and move in the input."""
    t.model({})
    s = t.start()
    s.type("one two three")
    s.key("C-w", "C-w", "C-a", "C-y")
    s.type("| ")
    s.wait(r"two three\| one")
    s.key("C-c")
    s.quit()


@test(new=True)
def broken_off_plain(t):
    """Without the full screen, the whole answer starts on a line of its own, and JSON says that it starts over."""
    t.model({"shaky": [{"text": "half an ans", "drop": "during"}, say("the whole answer")]})
    events = [json.loads(l) for l in t.run("-p", "--mode", "json", "shaky").stdout.splitlines()]
    check([e["startsOver"] for e in events if e["type"] == "retry"] == [True], f"{events}")
    s = t.start("--plain", ready=False)
    s.wait("Ctrl-D")
    s.type("shaky")
    s.key("Enter")
    s.wait(r"half.*\n(.*\n)*\s*the whole answer")
    s.key("C-d")
