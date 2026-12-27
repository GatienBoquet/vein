"""What the parity work adds. Wordings and keys that were not agreed on are matched loosely."""

import json
import os
import re
import shutil
import signal
import subprocess
import time

from bench import (
    HERE, MARK, bash, call, calls, check, images_of, fail, png, roles, say, test, text_of, tool_names, whole,
)

NODE = subprocess.run(["which", "node"], capture_output=True, text=True).stdout.strip()


# --- compaction


def small_enough(t, window):
    for e in t.entries():
        if "tokens" in e:
            check(e["tokens"] <= window, f"request {e['n']} ({e['kind']}) has {e['tokens']} tokens, over the window of {window}")


def study_in_window(t, *args):
    """Reads six files, which is far more than a window of 40,000 tokens holds."""
    t.big_files(6)
    t.model({"study": [call("read", path=f"big{n}.txt") for n in range(1, 7)] + [say("studied all")]})
    r = t.run("-p", *args, "study")
    check("studied all" in r.stdout, f"stdout: {r.stdout[-300:]!r}")
    small_enough(t, 40000)
    check(len(t.requests("summary")) >= 1, "nothing was summarised")
    last = t.requests()[-1]
    check(MARK in whole(last), "the summary is not in the conversation")
    check("FIRST-OF-1" not in whole(last), "what was summarised is still there")
    check("FIRST-OF-6" in whole(last), "the most recent result is gone")


@test(new=True)
def compact_near_limit(t):
    """With --window, a long task is summarised before it gets too long, and goes on."""
    study_in_window(t, "--window", "40000")


@test(new=True)
def compact_window_from_settings(t):
    """The window can come from settings.json."""
    settings(t, window=40000)
    study_in_window(t)


def survive_overflow(t, model):
    t.big_files(3)
    t.model({"study": [call("read", path=f"big{n}.txt") for n in range(1, 4)] + [say("studied all")]})
    r = t.run("-p", "--model", model, "study")
    check(len(t.requests("overflow")) >= 1, "the bench: the limit was never reached")
    check("studied all" in r.stdout, f"stdout: {r.stdout[-300:]!r}")
    check(len(t.requests("summary")) >= 1, "nothing was summarised")
    check(MARK in whole(t.requests()[-1]), "the summary is not in the conversation")


@test(new=True)
def compact_on_refusal(t):
    """When the server says the context is full, vein summarises and goes on."""
    survive_overflow(t, "gpt-ctx30000")


@test(new=True)
def compact_on_refusal_llama(t):
    """The same with the words llama.cpp uses."""
    survive_overflow(t, "llama-ctx30000")


def long_talk(t, v):
    """Three prompts, each with one big file."""
    for n, word in enumerate(("study", "ponder", "reflect"), 1):
        v.send(word)
        v.wait(f"finished with {n}")
        v.idle()


LONG_TALK = {
    word: [call("read", path=f"big{n}.txt"), say(f"finished with {n}")]
    for n, word in enumerate(("study", "ponder", "reflect"), 1)
}


@test(new=True)
def compact_command(t):
    """/compact summarises with a focus; -c afterwards carries on from the summary."""
    t.big_files(3)
    t.model({**LONG_TALK, "carry on": [say("carried on")], "much later": [say("still here")]})
    v = t.start()
    long_talk(t, v)
    v.send("/compact mind the PORT NUMBER")
    summary = t.request(1, "summary")
    check("PORT NUMBER" in whole(summary), "the focus does not reach the model")
    check("FIRST-OF-1" in whole(summary), "the summary is made without the old messages")
    t.until(lambda: t.entries()[-1].get("event") == "end", "the summary to arrive")
    v.idle()
    v.send("carry on")
    v.wait("carried on")
    q = t.request(7)
    check(MARK in whole(q) and "FIRST-OF-1" not in whole(q), "the conversation was not replaced by its summary")
    v.idle()
    v.quit()
    r = t.run("-c", "-p", "much later")
    check(r.stdout == "still here\n", f"stdout: {r.stdout!r}")
    q = t.request(8)
    check(MARK in whole(q) and "FIRST-OF-1" not in whole(q), "-c does not start from the summary")
    check("carried on" in whole(q), "-c lost what came after the summary")


@test(new=True)
def compact_nothing(t):
    """/compact in an empty conversation says something and does no harm."""
    t.model({"hello": [say("hi there")]})
    v = t.start()
    before = v.screen()
    v.send("/compact")
    t.until(lambda: "/compact" not in v.input() and v.screen() != before, "an answer to /compact")
    v.gone("no command")
    v.idle()
    v.send("hello")
    v.wait("hi there")


# --- messages during a task


@test(new=True)
def steer_enter(t):
    """Enter during a task: the message goes with the next call, after all current tool results."""
    t.model({
        "long job": [calls(bash("sleep 2; echo first"), bash("echo second")), say("wrong: not steered")],
        "change course": [bash("echo third"), say("on the new course")],
    })
    v = t.start("--auto")
    v.send("long job")
    v.wait("sleep 2")
    v.send("change course")
    v.wait("on the new course")
    q = t.request(2)
    check(roles(q) == ["system", "user", "assistant", "tool", "tool", "user"], f"roles: {roles(q)}")
    check(text_of(q["messages"][-1]) == "change course", f"last message: {q['messages'][-1]}")
    check("second" in text_of(q["messages"][-2]), "the second call was not run")
    v.idle()
    check(whole(t.requests()[-1]).count("change course") == 1, "the message was sent twice")


@test(new=True)
def steer_alt_enter(t):
    """Alt-Enter during a task: the message waits for its end."""
    t.model({"long job": [bash("sleep 2; echo first"), say("job finished")], "afterwards": [say("and now this")]})
    v = t.start("--auto")
    v.send("long job")
    v.wait("sleep 2")
    v.send("afterwards", key="M-Enter")
    v.wait("and now this")
    check(roles(t.request(2))[-1] == "tool", "the message did not wait")
    check(roles(t.request(3))[-2:] == ["assistant", "user"], f"roles: {roles(t.request(3))}")
    check("job finished" in whole(t.request(3)), "the task was cut short")


@test(new=True)
def steer_escape(t):
    """Esc gives messages the model did not get back to the input, from Enter and Alt-Enter alike."""
    t.model({"long job": [bash("sleep 3001"), say("wrong")], "again": [say("back on track")]})
    v = t.start("--auto")
    v.send("long job")
    t.until(lambda: t.alive("sleep 3001"), "the command to run")
    v.send("change course")
    v.send("afterwards", key="M-Enter")
    t.until(lambda: "afterwards" not in v.input(), "the input box to empty")
    v.key("Escape")
    v.idle()
    t.until(lambda: "change course" in v.input() and "afterwards" in v.input(), "both messages in the input box", 5)
    check(len(t.requests()) == 1, "a message was sent after Esc")
    v.key("C-c")
    v.send("again")
    v.wait("back on track")
    check("change course" not in whole(t.request(2)), "the message was both returned and sent")


# --- thinking


@test(new=True)
def thinking_command(t):
    """/thinking high is sent, saved, and used by the next run."""
    v = t.start()
    v.send("/thinking high")
    t.until(lambda: "thinking" not in v.input(), "the input box to empty")
    v.send("one")
    check(t.request(1).get("reasoning_effort") == "high", f"reasoning_effort: {t.request(1).get('reasoning_effort')}")
    v.wait("you said")
    v.idle()
    v.quit()
    saved = t.config / "settings.json"
    check(saved.exists(), "settings.json was not written")
    check("high" in [x for x in json.loads(saved.read_text()).values()], f"settings.json: {saved.read_text()}")
    t.run("-p", "two")
    check(t.request(2).get("reasoning_effort") == "high", "the next run does not use the saved level")


@test(new=True)
def thinking_option(t):
    """--thinking LEVEL is sent; without it nothing is; a wrong level is refused."""
    t.run("-p", "one")
    check("reasoning_effort" not in t.request(1), "a level is sent without being asked for")
    t.run("-p", "--thinking", "high", "two")
    check(t.request(2).get("reasoning_effort") == "high", f"reasoning_effort: {t.request(2).get('reasoning_effort')}")
    t.run("-p", "--thinking", "off", "three")
    check(t.request(3).get("reasoning_effort") in (None, "none"), "off is sent as a level")
    r = t.run("-p", "--thinking", "enormous", "four", code=2)
    check("thinking" in r.stderr, f"stderr: {r.stderr!r}")


@test(new=True)
def thinking_cycle(t):
    """Shift-Tab goes through the levels."""
    v = t.start("--thinking", "low")
    levels = []
    for n in range(1, 4):
        v.send(f"prompt {n}")
        levels.append(t.request(n).get("reasoning_effort"))
        v.wait(f"you said: prompt {n}")
        v.idle()
        v.key("BTab")
    check(levels[0] == "low" and len(set(levels)) == 3, f"levels: {levels}")


# --- files in the input


def some_files(t):
    t.file("src/alpha_module.txt")
    t.file("src/beta.txt")
    t.file("alpha_hidden.log")
    t.file("build/alpha_built.txt")
    t.file(".gitignore", "*.log\nbuild/\n")


def choose_file(t):
    some_files(t)
    v = t.start()
    v.type("look at @alph")
    v.wait("src/alpha_module\\.txt")
    v.gone("beta\\.txt")
    shown = v.screen()
    v.key("Enter")
    t.until(lambda: "alpha_module.txt" in v.input(), "the path in the input box")
    check(t.requests() == [], "Enter sent the prompt instead of choosing")
    v.type("please")
    v.key("Enter")
    prompt = text_of(t.request(1)["messages"][-1])
    check(re.match(r"look at @?src/alpha_module\.txt ?please", prompt), f"prompt: {prompt!r}")
    return shown


@test(new=True)
def file_menu(t):
    """@ lists files, without those git ignores; Enter puts the path in the input."""
    subprocess.run(["git", "init", "-q", str(t.project)], check=True)
    shown = choose_file(t)
    check("alpha_hidden" not in shown and "alpha_built" not in shown, "ignored files are listed")
    check(".git/" not in shown, "git's own files are listed")


@test(new=True)
def file_menu_without_git(t):
    """The menu also works in a folder that is no repository."""
    choose_file(t)


@test(new=True)
def file_menu_escape(t):
    """Esc closes the menu and leaves the text, and an address with @ can be sent."""
    some_files(t)
    v = t.start()
    v.type("ask @alph")
    v.wait("src/alpha_module\\.txt")
    v.key("Escape")
    v.gone("alpha_module")
    check("ask @alph" in v.input(), f"input: {v.input()!r}")
    v.key("Enter")
    check(text_of(t.request(1)["messages"][-1]) == "ask @alph", "the prompt was changed")


# --- pictures


def one_picture(request, data):
    got = images_of(request)
    check(len(got) == 1, f"{len(got)} pictures in the request")
    check(got[0] == data, "the picture is not the one in the file")


@test(new=True)
def image_argument(t):
    """@shot.png on the command line sends the picture, and -c sends it again."""
    t.file("shot.png", png(1))
    t.run("-p", "@shot.png", "what is this")
    q = t.request(1)
    one_picture(q, png(1))
    check("what is this" in text_of(q["messages"][-1]), "the prompt is gone")
    t.run("-c", "-p", "and now")
    one_picture(t.request(2), png(1))


@test(new=True)
def image_argument_wrong(t):
    """A missing picture is an error, not a silent prompt."""
    r = t.run("-p", "@nowhere.png", "what is this", code=None)
    check(r.returncode != 0 and "nowhere.png" in r.stderr, f"exit code {r.returncode}, stderr: {r.stderr!r}")
    check(t.requests() == [], "a request was sent")


@test(new=True)
def image_pasted_path(t):
    """The path of a picture pasted or dropped into the input sends the picture."""
    shot = t.file("my shot.png", png(2))
    v = t.start()
    empty = v.screen()
    v.paste(f"'{shot}'")
    t.until(lambda: v.screen() != empty, "a sign of the paste on the screen")
    v.type(" what is this")
    v.wait("what is this")
    v.key("Enter")
    one_picture(t.request(1), png(2))
    check("what is this" in text_of(t.request(1)["messages"][-1]), "the prompt is gone")


@test(new=True)
def image_read_tool(t):
    """read on a picture shows it to the model, also between other calls."""
    t.file("shot.png", png(3))
    t.model({"look": [calls(call("read", path="shot.png"), bash("echo beside")), say("a red square")]})
    r = t.run("-p", "look")
    check(r.stdout == "a red square\n", f"stdout: {r.stdout!r}")
    one_picture(t.request(2), png(3))


# Stands in for Windows. It runs no PowerShell: it looks for how the script wants the picture, in a
# file or as base64, and for the fixed strings the script puts round its answer. So it shows that
# vein handles the answer, not that the script works on Windows.
POWERSHELL = r'''#!/usr/bin/env python3
import base64, os, re, sys
args = sys.argv[1:]
script = " ".join(args)
for i, a in enumerate(args):
    if a.lower() in ("-encodedcommand", "-enc", "-e", "-ec"):
        script = base64.b64decode(args[i + 1]).decode("utf-16-le")
if args and args[-1] == "-" or not args:
    script += sys.stdin.read()
for name, value in os.environ.items():
    script = re.sub(r"\$env:" + name + r"\b", lambda m: "'" + value + "'", script, flags=re.I)
with open("ROOT/powershell.log", "a") as f:
    f.write(script + "\n")
if re.search("Set-Clipboard|SetText", script, re.I):
    with open("ROOT/clip.exe.got", "a") as f:
        f.write(script + ("" if sys.stdin.isatty() else sys.stdin.read()))
    sys.exit()
before = re.search(r"'([^']*)'\s*\+\s*\[(?:System\.)?Convert\]::ToBase64String", script)
round_it = re.search(r"Write\w*[(\s]\s*'([^']*)'\s*\+\s*(\$\w+)\s*\+\s*'([^']*)'", script)

def answer(text):
    print(round_it[1] + text + round_it[3] if round_it else text, end="\r\n")

if os.path.exists("CLIP.PNG"):
    data = open("CLIP.PNG", "rb").read()
    paths = [p for p in re.findall(r"""['"]([^'"]*[\\/][^'"]*)['"]""", script)]
    if re.search(r"ToBase64String", script, re.I):
        answer((before[1] if before else "") + base64.b64encode(data).decode())
    elif paths and re.search(r"Save|WriteAllBytes", script):
        p = re.sub(r"^\\\\wsl(\.localhost|\$)\\\w+", "", paths[-1], flags=re.I).replace("\\", "/")
        open(p, "wb").write(data)
        print("ok", end="\r\n")
    else:
        sys.stdout.buffer.write(data)
elif round_it:
    first = re.search(re.escape(round_it[2]) + r"\s*=\s*'([^']*)'", script)
    answer(first[1] if first else "")
'''

WSLPATH = r'''#!/usr/bin/env python3
import sys
flags = "".join(a for a in sys.argv[1:] if a.startswith("-"))
p = [a for a in sys.argv[1:] if not a.startswith("-")][0]
if "w" in flags:
    print("\\\\wsl.localhost\\Ubuntu" + p.replace("/", "\\"))
elif "m" in flags:
    print("//wsl.localhost/Ubuntu" + p)
else:
    p = p.replace("\\", "/")
    print(p.replace("//wsl.localhost/Ubuntu", "") if p.startswith("//") else "/mnt/" + p[0].lower() + p[2:])
'''


def windows(t):
    """Makes the surroundings look like WSL. The clipboard's picture is clip.png in the test's folder."""
    t.program("powershell.exe", POWERSHELL.replace("CLIP.PNG", str(t.root / "clip.png")).replace("ROOT", str(t.root)))
    t.program("wslpath", WSLPATH)
    t.program("clip.exe", f'#!/bin/sh\ncat > "{t.root}/clip.exe.got"\n')
    t.env.update(WSL_DISTRO_NAME="Ubuntu", WSL_INTEROP="/run/WSL/1_interop")


@test(new=True)
def image_clipboard(t):
    """Ctrl-V under WSL takes the picture from the Windows clipboard."""
    windows(t)
    (t.root / "clip.png").write_bytes(png(4))
    v = t.start()
    v.key("C-v")
    t.until(lambda: (t.root / "powershell.log").exists(), "powershell.exe to be asked")
    v.wait("image|picture|clipboard|png", what="a sign of the picture on the screen")
    v.type("what is this")
    v.wait("what is this")
    v.key("Enter")
    one_picture(t.request(1), png(4))


@test(new=True)
def image_clipboard_empty(t):
    """Ctrl-V without a picture on the clipboard does no harm."""
    windows(t)
    v = t.start()
    v.key("C-v")
    t.until(lambda: (t.root / "powershell.log").exists(), "powershell.exe to be asked")
    v.send("hello")
    check(images_of(t.request(1)) == [], "there is a picture")
    v.wait("you said: ")


# --- skills and templates


def skill(name, body, description):
    return f"---\nname: {name}\ndescription: {description}\n---\n\n{body}\n"


@test(new=True)
def skill_of_user(t):
    """A skill's description is always in the prompt, its body only when it is asked for."""
    t.file("skills/tidy-up/SKILL.md", skill("tidy-up", "BODY-OF-TIDY", "Use when WARDROBES are messy."), t.config)
    t.model({"BODY-OF-TIDY": [say("tidied")], "tidy-up": [say("name only")]})
    t.run("-p", "hello")
    system = text_of(t.request(1)["messages"][0])
    check("WARDROBES" in system and "tidy-up" in system, "the skill is not in the system prompt")
    check(str(t.config / "skills/tidy-up/SKILL.md") in system, "the model is not told where the skill is")
    check("BODY-OF-TIDY" not in system, "the whole skill is in the system prompt")
    v = t.start()
    v.send("/skill:tidy-up the top shelf")
    prompt = text_of(t.request(2)["messages"][-1])
    check("BODY-OF-TIDY" in prompt and "the top shelf" in prompt, f"prompt: {prompt[:300]!r}")
    check("description:" not in prompt, "the front matter is sent")
    v.wait("tidied")


@test(new=True)
def skill_unknown(t):
    """/skill:NAME for a skill that is not there is an error, not a prompt."""
    v = t.start()
    v.send("/skill:nothing")
    v.wait("no .*(skill|command)|not .*(found|skill)|unknown")
    check(t.requests() == [], "it was sent to the model")


@test(new=True)
def template(t):
    """/name runs the template prompts/name.md with its arguments."""
    t.file("prompts/inspect.md", "---\ndescription: Look closely\n---\nInspect $1 first. All: $@.\n", t.config)
    v = t.start()
    v.type("/insp")
    v.wait("look closely")
    v.key("C-c")
    v.send('/inspect "the lock" window')
    prompt = text_of(t.request(1)["messages"][-1]).strip()
    check(re.fullmatch(r'Inspect the lock first\. All: "?the lock"? window\.', prompt), f"prompt: {prompt!r}")


def with_project_skill(t):
    t.file(".agents/skills/local-trick/SKILL.md", skill("local-trick", "BODY-OF-TRICK", "Use for TRICKS."))


def answer_trust(v, key):
    v.wait("trust", what="the question whether to trust the folder")
    v.key(key)
    try:
        v.gone("trust", 1)
    except AssertionError:
        v.key("Enter")
        v.gone("trust.*\\?", 3)


@test(new=True)
def trust_yes(t):
    """Project skills are used after the question, which is asked once for a folder."""
    with_project_skill(t)
    v = t.start(ready=False)
    answer_trust(v, "y")
    v.wait("╰")
    v.send("hello")
    check("TRICKS" in whole(t.request(1)), "the project's skill is not used")
    v.wait("you said")
    v.idle()
    v.quit()
    v = t.start()
    v.send("hello again")
    check("TRICKS" in whole(t.request(2)), "the folder is no longer trusted the next time")


@test(new=True)
def trust_no(t):
    """After a no, project skills stay out."""
    with_project_skill(t)
    v = t.start(ready=False)
    answer_trust(v, "n")
    v.wait("╰")
    v.send("hello")
    check("TRICKS" not in whole(t.request(1)), "the project's skill is used all the same")


@test(new=True)
def trust_print_mode(t):
    """-p cannot ask, so it leaves the skills of an unknown folder out and uses the user's."""
    with_project_skill(t)
    t.file("skills/mine/SKILL.md", skill("mine", "BODY-OF-MINE", "Use for MITTENS."), t.config)
    t.run("-p", "hello")
    check("MITTENS" in whole(t.request(1)), "the user's skill is not used")
    check("TRICKS" not in whole(t.request(1)), "the project's skill is used without a question")


# --- settings


def settings(t, **values):
    """Writes settings.json. The address goes in under both spellings, as none was agreed on."""
    if "base_url" in values:
        values["baseUrl"] = values["base_url"]
    t.file("settings.json", json.dumps(values), t.config)


@test(new=True)
def settings_order(t):
    """The command line wins over the environment, which wins over settings.json."""

    def address(name):
        return f"http://127.0.0.1:{t.port}/{name}/v1"  # the mock answers under any prefix

    def used():
        e = [e for e in t.entries() if e.get("kind") == "chat"][-1]
        return e["path"].split("/")[1], e["body"]["model"]

    settings(t, model="file-model", base_url=address("file"))
    env = {"OPENAI_BASE_URL": address("env"), "VEIN_MODEL": "env-model"}
    t.run("-p", "--base-url", address("cli"), "--model", "cli-model", "hello", env=env)
    check(used() == ("cli", "cli-model"), f"with all three: {used()}")
    t.run("-p", "hello", env=env)
    check(used() == ("env", "env-model"), f"with environment and file: {used()}")
    del t.env["OPENAI_BASE_URL"], t.env["VEIN_MODEL"]
    t.run("-p", "--base-url", address("cli"), "hello")
    check(used() == ("cli", "file-model"), f"with the model from the file: {used()}")
    if not t.isolated:
        return  # a vein that ignored the file would now go to the real server
    t.run("-p", "hello")
    check(used() == ("file", "file-model"), f"with the file alone: {used()}")


@test(new=True)
def settings_thinking(t):
    """A thinking level in settings.json is used, and the command line wins over it."""
    settings(t, thinking="low")
    t.run("-p", "one")
    check(t.request(1).get("reasoning_effort") == "low", f"from the file: {t.request(1).get('reasoning_effort')}")
    t.run("-p", "--thinking", "high", "two")
    check(t.request(2).get("reasoning_effort") == "high", f"with --thinking: {t.request(2).get('reasoning_effort')}")


@test(new=True)
def settings_kept(t):
    """Saving a setting keeps the keys vein does not know."""
    settings(t, model="file-model", somebody_elses={"a": [1, 2]})
    v = t.start()
    v.send("/thinking medium")
    saved = t.config / "settings.json"
    t.until(lambda: "medium" in saved.read_text(), "the level in settings.json")
    now = json.loads(saved.read_text())
    check(now.get("somebody_elses") == {"a": [1, 2]} and now.get("model") == "file-model", f"settings.json: {now}")


@test(new=True)
def settings_damaged(t):
    """A settings.json that is no JSON is told about and left as it is."""
    t.file("settings.json", '{"model": ', t.config)
    r = t.run("-p", "hello", code=None)
    check("settings.json" in r.stderr, f"stderr: {r.stderr!r}")
    check((t.config / "settings.json").read_text() == '{"model": ', "the file was changed")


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
