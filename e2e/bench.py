"""What the tests stand on: a scripted model, vein in a terminal or as a plain command, and waiting."""

import base64
import json
import os
import re
import selectors
import shutil
import signal
import struct
import subprocess
import tempfile
import time
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOCKET = f"ve2e-{os.getpid()}"  # one for each run, so that two runs do not meet
MARK = "KEPT-7431"  # what the mock puts in every summary
ISOLATED = False  # whether the real network is out of reach; run.py sets it
TESTS = []  # (name, new, function), in the order they are written


class Failure(AssertionError):
    """A behaviour that is not as it should be."""


def test(new=False):
    """Registers a test. `new` marks behaviour the parity work adds."""

    def add(f):
        TESTS.append((f.__name__, new, f))
        return f

    return add


def check(ok, message):
    if not ok:
        raise Failure(message)


# --- steps for the model's script; the fields are explained in mock.mjs


def say(text, **more):
    return {"text": text, **more}


def call(name, _text="", **args):
    return {"text": _text, "calls": [{"name": name, "args": args}]}


def calls(*steps):
    """Several tool calls in one reply."""
    return {"calls": [c for s in steps for c in s["calls"]]}


def bash(command):
    return call("bash", command=command)


def fail(status, message="The mock was told to fail."):
    return {"status": status, "message": message}


# --- what a request holds


def text_of(message):
    content = message.get("content")
    if isinstance(content, list):
        return "\n".join(p.get("text", "") for p in content)
    return content or ""


def images_of(request):
    """The pictures in a request, decoded."""
    urls = [
        p["image_url"]["url"]
        for m in request["messages"]
        if isinstance(m.get("content"), list)
        for p in m["content"]
        if p["type"] == "image_url"
    ]
    return [base64.b64decode(u.split(",", 1)[1]) for u in urls]


def roles(request):
    return [m["role"] for m in request["messages"]]


def whole(request):
    """Everything the model gets to read, for looking whether something is in it."""
    return "\n".join(text_of(m) for m in request["messages"])


def tool_names(request):
    return [t["function"]["name"] for t in request.get("tools", [])]


def png(shade):
    """A picture of 4 by 4 pixels, different for every `shade`."""

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    rows = b"".join(b"\0" + bytes([shade, 0, 255 - shade] * 4) for _ in range(4))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", 4, 4, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(rows))
        + chunk(b"IEND", b"")
    )


def tmux(*args, check_status=True):
    r = subprocess.run(["tmux", "-L", SOCKET, "-f", "/dev/null", *args], capture_output=True, text=True)
    if check_status and r.returncode != 0:
        raise RuntimeError(f"tmux {args[0]}: {r.stderr.strip()}")
    return r.stdout


def shut_down():
    """Ends this run's tmux server and removes its socket."""
    path = tmux("display-message", "-p", "#{socket_path}", check_status=False).strip()
    tmux("kill-server", check_status=False)
    if path:
        Path(path).unlink(missing_ok=True)


class Bench:
    """One test's world: a temporary home and project, the mock model, and what was started."""

    def __init__(self, name, vein, port, patience=1.0):
        self.name, self.vein, self.port, self.patience = name, str(vein), port, patience
        self.root = Path(tempfile.mkdtemp(prefix="ve2e-"))
        self.id = self.root.name
        self.home = self.root / "home"
        self.config = self.home / ".vein"
        self.project = self.root / "project"
        self.bin = self.root / "bin"
        for d in (self.config, self.project, self.bin):
            d.mkdir(parents=True)
        self.script, self.log = self.root / "script.json", self.root / "requests.jsonl"
        self.log.touch()
        self.model({})
        self.servers, self.terminals = [], []
        self.isolated = ISOLATED
        self.killed = False
        self.url = f"http://127.0.0.1:{port}/v1"
        # Everything started from here carries VEIN_E2E, which is how it is found again.
        self.env = {
            "HOME": str(self.home),
            "VEIN_DIR": str(self.config),
            "PATH": f"{self.bin}:/usr/local/bin:/usr/bin:/bin",
            "TERM": "xterm-256color",
            "LANG": "C.UTF-8",
            "OPENAI_BASE_URL": self.url,
            "OPENAI_API_KEY": "test-key",
            "VEIN_MODEL": "test-model",
            "VEIN_E2E": self.id,
        }
        try:
            self.serve("mock.mjs", port, self.script, self.log)
        except BaseException:
            self.close()
            raise

    # --- setting the scene

    def model(self, keywords, **more):
        """Tells the model what to answer to prompts that contain a keyword."""
        self.script.write_text(json.dumps({"keywords": keywords, **more}))

    def serve(self, file, *args):
        """Starts one of the servers here and waits until it listens."""
        node = shutil.which("node") or "node"
        errors = self.root / f"{file}.err"
        with errors.open("w") as log:
            p = subprocess.Popen([node, str(HERE / file), *map(str, args)], stdout=subprocess.PIPE, stderr=log, env={"PATH": os.environ["PATH"]})
        self.servers.append(p)
        deadline = time.monotonic() + 10 * self.patience
        reply = b""
        with selectors.DefaultSelector() as selector:
            selector.register(p.stdout, selectors.EVENT_READ)
            while len(reply) < 1024 and selector.select(max(0, deadline - time.monotonic())):
                chunk = os.read(p.stdout.fileno(), 1024)
                if not chunk:
                    break
                reply += chunk
                if b"\n" in reply:
                    if reply.split(b"\n", 1)[0].strip() == b"ready":
                        return
                    break
        raise RuntimeError(f"{file} did not start: {errors.read_text(errors='replace')[-600:]}")

    def file(self, path, content="", under=None):
        """Writes a file, by default into the project."""
        p = (under or self.project) / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(content) if isinstance(content, bytes) else p.write_text(content)
        return p

    def program(self, name, source):
        """Puts a program first on vein's PATH."""
        self.file(name, source, self.bin).chmod(0o755)

    def big_files(self, count):
        """Files of some 11,500 tokens each, `big1.txt` and on. Each starts with a word of its own."""
        for n in range(1, count + 1):
            self.file(f"big{n}.txt", f"FIRST-OF-{n}\n" + f"{n} {'abcdefg ' * 9}\n" * 620)

    # --- running vein

    def run(self, *args, input=None, timeout=60, env=None, code=0):
        """Runs vein without a terminal and checks its exit code. None accepts any."""
        r = subprocess.run(
            [self.vein, *map(str, args)], cwd=self.project, env={**self.env, **(env or {})}, text=True, errors="replace",
            input=input or "", capture_output=True, timeout=timeout * self.patience,
        )
        if code is not None and r.returncode != code:
            raise Failure(f"vein {' '.join(map(str, args))[:80]}: exit code {r.returncode}, not {code}\nstdout: {r.stdout[-800:]}\nstderr: {r.stderr[-800:]}")
        return r

    def start(self, *args, ready=True, size=(110, 36)):
        """Starts vein in a terminal."""
        t = Terminal(self, args, size)
        self.terminals.append(t)
        if ready:
            t.wait("╰", what="the input box")
        return t

    # --- looking at what happened

    def until(self, probe, what, timeout=10):
        """Waits for `probe` to give something true, and returns it."""
        end = time.monotonic() + timeout * self.patience
        while True:
            got = probe()
            if got:
                return got
            if self.killed or time.monotonic() > end:
                raise Failure(f"waited {timeout} s for {what}")
            time.sleep(0.04)

    def entries(self, path=None):
        """The complete lines of a log."""
        path = path or self.log
        if not path.exists():
            return []
        with path.open("rb") as log:
            return [json.loads(line) for line in log if line.endswith(b"\n")]

    def requests(self, kind="chat"):
        """The bodies of the requests so far. `kind` is chat, summary or overflow."""
        return [e["body"] for e in self.entries() if e.get("kind") == kind]

    def request(self, n, kind="chat", timeout=10):
        """The nth request, from 1, as soon as it is there."""
        def lookup():
            requests = self.requests(kind)
            return requests[n - 1:n]

        return self.until(lookup, f"{kind} request {n}", timeout)[0]

    def processes(self):
        """Pid and command line of everything vein started, vein included."""
        found = {}
        for d in Path("/proc").iterdir():
            if not d.name.isdigit() or int(d.name) == os.getpid():
                continue
            try:
                if (d / "comm").read_text().startswith("tmux"):
                    continue  # its command line is that of the first session
                line = (d / "cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace").strip()
                mine = f"VEIN_E2E={self.id}".encode() in (d / "environ").read_bytes().split(b"\0") or f"/{self.id}/" in line
                if line and mine and int(d.name) not in {s.pid for s in self.servers}:
                    found[int(d.name)] = line
            except OSError:
                continue  # it ended meanwhile
        return found

    def alive(self, text):
        """Pids whose command line contains `text`."""
        return [pid for pid, line in self.processes().items() if text in line]

    # --- the end

    def verdict(self):
        """What has to hold after every test: the model never had to refuse a malformed request."""
        for e in self.entries():
            if e.get("event") == "crash":
                raise RuntimeError(f"the mock failed: {e['error']}")
            if e.get("bad"):
                raise Failure(f"the server refused request {e['n']}: {'; '.join(e['bad'])[:600]}")

    def kill_all(self):
        """Ends everything this test started, and nothing else. What it waits for then fails."""
        self.killed = True
        for t in self.terminals:
            tmux("kill-session", "-t", f"={t.session}", check_status=False)
        for s in self.servers:
            s.kill()
            s.wait()
        for pid in self.processes():
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass

    def close(self, keep=False):
        self.kill_all()
        for s in self.servers:
            s.stdout.close()
        if not keep:
            shutil.rmtree(self.root, ignore_errors=True)


class Terminal:
    """vein in a tmux pane. The wrapper notes the terminal's settings before and after."""

    def __init__(self, bench, args, size):
        self.bench = bench
        n = len(bench.terminals) + 1
        self.session = f"{bench.id}-{n}"
        self.notes = bench.root / f"terminal-{n}"
        self.notes.mkdir()
        wrapper = (
            'notes=$1; shift; stty -a > "$notes/before"; "$@"; code=$?; stty -a > "$notes/after"; '
            'echo "$code" > "$notes/code"; echo "[vein exited with $code]"; exec sleep 600'
        )
        env = [f"{k}={v}" for k, v in bench.env.items()]
        tmux(
            "new-session", "-d", "-s", self.session, "-x", str(size[0]), "-y", str(size[1]), "-c", str(bench.project),
            "env", "-i", *env, "bash", "-c", wrapper, "wrapper", str(self.notes), bench.vein, *map(str, args),
        )
        # Lets a program set the clipboard, which is then a tmux buffer.
        tmux("set-option", "-s", "set-clipboard", "on")

    # --- typing

    def dismiss(self):
        """Closes whatever a command may have opened."""
        self.key("Escape")
        time.sleep(0.2)  # or the next key would be taken for Alt with that key

    def key(self, *names):
        """Presses keys by their tmux names: Enter, Escape, M-Enter, BTab, C-c."""
        tmux("send-keys", "-t", f"={self.session}:", *names)

    def type(self, text):
        # tmux takes a last semicolon for its own.
        tmux("send-keys", "-t", f"={self.session}:", "-l", "--", re.sub(r";$", r"\\;", text))

    def send(self, text, key="Enter"):
        """Types a line, waits until it shows, and sends it."""
        self.type(text)
        self.bench.until(lambda: text.strip()[-12:] in self.input(), f"{text!r} in the input box")
        self.key(key)

    def raw(self, text):
        """Sends bytes as they are, for keys tmux has no name for."""
        tmux("send-keys", "-t", f"={self.session}:", "-H", *(f"{b:02x}" for b in text.encode()))

    def paste(self, text):
        """Pastes as a terminal does, in brackets when vein asked for them."""
        name = f"{self.session}-paste"
        tmux("set-buffer", "-b", name, "--", text)
        tmux("paste-buffer", "-d", "-p", "-r", "-b", name, "-t", f"={self.session}:")

    def resize(self, width, height):
        tmux("resize-window", "-t", f"={self.session}:", "-x", str(width), "-y", str(height))

    # --- looking

    def screen(self, colors=False):
        return tmux("capture-pane", "-p", *(["-e"] if colors else []), "-t", f"={self.session}:")

    def input(self):
        """What the input box shows: the text of the last box with round corners."""
        lines = self.screen().splitlines()
        bottom = max((i for i, l in enumerate(lines) if "╰" in l), default=0)
        top = max((i for i, l in enumerate(lines[:bottom]) if "╭" in l), default=bottom)
        return "\n".join(l.strip().strip("│").strip() for l in lines[top + 1 : bottom])

    def wait(self, pattern, timeout=10, what=None):
        """Waits until the screen matches a pattern (case matters only in capitals)."""
        flags = 0 if re.search(r"(?<!\\)[A-Z]", pattern) else re.I
        return self.bench.until(lambda: re.search(pattern, self.screen(), flags), what or f"/{pattern}/ on the screen", timeout)

    def gone(self, pattern, timeout=10):
        """Waits until the screen no longer matches."""
        self.bench.until(lambda: not re.search(pattern, self.screen(), re.I), f"/{pattern}/ to leave the screen", timeout)

    def idle(self, timeout=15):
        """Waits for the end of the task."""
        self.gone("working|esc stops|run this\\?", timeout)

    def clipboard(self):
        """What programs handed to the terminal's clipboard, every tmux buffer."""
        names = tmux("list-buffers", "-F", "#{buffer_name}", check_status=False).split()
        return [tmux("show-buffer", "-b", n, check_status=False) for n in names]

    def flag(self, name):
        return tmux("display-message", "-p", "-t", f"={self.session}:", f"#{{{name}}}").strip()

    # --- the process

    def pid(self):
        """vein's own pid."""
        return self.bench.until(lambda: self._pid(), "vein's process")

    def _pid(self):
        shell = self.flag("pane_pid")
        for p in Path("/proc").iterdir():
            try:
                if p.name.isdigit() and (p / "stat").read_text().rsplit(")", 1)[1].split()[1] == shell:
                    return int(p.name)
            except OSError:
                continue
        return None

    def code(self, timeout=10):
        """vein's exit code, once it has ended."""
        f = self.notes / "code"
        return int(self.bench.until(lambda: f.exists() and f.read_text().strip(), "vein to exit", timeout))

    def quit(self):
        self.send("/quit")
        check(self.code() == 0, f"/quit: exit code {self.code()}")

    def restored(self):
        """The terminal is as vein found it."""
        self.wait(r"\[vein exited with")
        # The first line has the size, which a test may change.
        before, after = ((self.notes / f).read_text().split("\n", 1)[1] for f in ("before", "after"))
        check(before == after, f"stty differs:\n{before}\n{after}")
        for flag, want in (("alternate_on", "0"), ("cursor_flag", "1"), ("mouse_any_flag", "0"), ("keypad_flag", "0")):
            check(self.flag(flag) == want, f"{flag} is {self.flag(flag)} after vein ended")
