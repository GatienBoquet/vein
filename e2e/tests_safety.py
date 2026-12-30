"""What must not be lost, leaked or left running, whatever goes wrong."""

import os

from bench import bash, check, say, test
from tests_pi import results


@test(new=True)
def chatty_server(t):
    """A server left in the background goes on when it writes, also after vein has ended, and leaves nothing behind."""
    server = "python3 -u -c 'import time\nwhile True: print(\"GET / 200\"); time.sleep(0.05)' & echo $! > pid"
    t.model({"go": [bash(server), bash("sleep 1; kill -0 $(cat pid) && echo up"), say("ok")]})
    t.run("-p", "go")
    check("up" in results(t.requests()[-1])[1], f"{results(t.requests()[-1])}")
    pid = int((t.project / "pid").read_text())
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        check(False, "the server ended with vein")
    os.kill(pid, 9)
    t.until(lambda: not t.alive("cat"), "the reader of its output to end", 3)


@test(new=True)
def plain_stopped(t):
    """In a line-by-line chat, Ctrl-C ends vein and the command it runs, and at once while it waits for a line."""
    t.model({"go": [bash("sleep 72.5; true"), say("ok")]})
    s = t.start("--plain", ready=False)
    s.wait("Ctrl-D")
    s.type("go")
    s.key("Enter")
    t.until(lambda: t.alive("sleep 72.5"), "the command to run")
    s.key("C-c")
    check(s.code(5) == 130, "another exit code")
    t.until(lambda: not t.alive("sleep 72.5"), "the command to end", 3)
    s = t.start("--plain", ready=False)
    s.wait("Ctrl-D")
    s.key("C-c")
    check(s.code(1) == 130, "it did not end at once")


@test(new=True)
def no_foreign_session(t):
    """-c does not go on with the conversation of another folder whose name only looks the same."""
    t.model({"secret": [say("noted")], "hello": [say("hi")]})
    here = t.project
    for name in ["a-b", "a/b"]:
        (here / name).mkdir(parents=True)
    t.project = here / "a-b"
    t.run("-p", "the secret")
    t.project = here / "a/b"
    t.run("-c", "-p", "hello")
    check(len(t.requests()[-1]["messages"]) == 2, f"{t.requests()[-1]['messages']}")
    t.project = here / "a-b"
    t.run("-c", "-p", "hello")
    check(len(t.requests()[-1]["messages"]) == 4, f"{t.requests()[-1]['messages']}")
    t.project = here


@test(new=True)
def endless_wait(t):
    """A server that asks for more time than there is gets an answer for the user, not a crash."""
    t.model({"go": [{"status": 429, "message": "slow down", "wait": 20000000000000000}]})
    r = t.run("-p", "go", code=1)
    check("slow down" in r.stderr and "trap" not in r.stderr, r.stderr)

