"""What the parity work adds. Wordings and keys that were not agreed on are matched loosely."""

import json
import re
import subprocess

from bench import MARK, bash, call, calls, check, images_of, png, roles, say, test, text_of, whole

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
