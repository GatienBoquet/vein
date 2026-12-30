#!/usr/bin/env python3
"""Runs vein as a user would, against a scripted model, and judges what it does.

    python3 e2e/run.py                          every test
    python3 e2e/run.py steer_enter 'mcp_*'      some of them, by name or pattern
    python3 e2e/run.py --today                  only what worked before the parity work
    python3 e2e/run.py --vein ./vein --keep     another binary; keep each test's folder

It needs tmux, node and git. It runs in a network namespace of its own where the system allows that,
so that nothing can reach the real network. Ports 8120 to 8129, two for each job.
"""

import argparse
import fcntl
import fnmatch
import math
import os
import queue
import signal
import socket
import struct
import sys
import threading
import time
import traceback
from pathlib import Path

import bench
import tests_new  # noqa: F401  (registers its tests)
import tests_more  # noqa: F401
import tests_outside  # noqa: F401
import tests_pi  # noqa: F401
import tests_safety  # noqa: F401
import tests_today  # noqa: F401


def isolate():
    """Leaves this process, and all it starts, no network but 127.0.0.1. Says whether that worked."""
    uid, gid = os.getuid(), os.getgid()
    try:
        os.unshare(os.CLONE_NEWNET | (os.CLONE_NEWUSER if uid != 0 else 0))
        if uid != 0:
            Path("/proc/self/setgroups").write_text("deny")
            Path("/proc/self/uid_map").write_text(f"{uid} {uid} 1")
            Path("/proc/self/gid_map").write_text(f"{gid} {gid} 1")
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            up = struct.pack("16sH14x", b"lo", 0x1 | 0x40)  # IFF_UP | IFF_RUNNING
            fcntl.ioctl(s, 0x8914, up)  # SIOCSIFFLAGS
        return True
    except (OSError, AttributeError):  # not allowed here, or Python before 3.12
        print("No network namespace here: a vein that ignored its settings could reach the network.")
        return False


open_now = set()  # benches of the tests under way


def run_one(name, function, args, port):
    """Runs one test. The answer is what went wrong, empty when nothing did, and the last screen."""
    b, wrong, screens = None, "", ""
    try:
        b = bench.Bench(name, args.vein, port, args.patience)
        open_now.add(b)
        function(b)
        b.verdict()
    except bench.Failure as e:
        wrong = str(e)
        try:
            b.verdict()
        except bench.Failure as deeper:
            wrong = f"{wrong}\nAlso, {deeper}" if str(deeper) != wrong else wrong
        except RuntimeError as broken:
            wrong = f"{wrong}\nAlso, {broken}"
    except Exception:
        wrong = "the bench itself: " + traceback.format_exc(limit=-3)
    if b:
        if wrong:
            for t in b.terminals:
                try:
                    screens += "\n".join(l.rstrip() for l in t.screen().splitlines()).rstrip() + "\n"
                except RuntimeError as e:
                    screens += f"({e})\n"
            if args.keep:
                wrong += f"\nkept in {b.root}"
        b.close(args.keep)
        open_now.discard(b)
    return wrong, screens


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("names", nargs="*", help="names or patterns; all tests without any")
    p.add_argument("--vein", default=Path(__file__).resolve().parent.parent / "vein", type=Path, help="the binary to judge")
    p.add_argument("--today", action="store_true", help="only tests of behaviour from before the parity work")
    p.add_argument("--new", action="store_true", help="only tests of what the parity work adds")
    p.add_argument("--list", action="store_true", help="list the tests")
    p.add_argument("--keep", action="store_true", help="keep each test's folder, with the request log")
    p.add_argument("--jobs", type=int, default=2, help="tests at the same time, at most 5 (default 2)")
    p.add_argument("--port", type=int, default=8120, help="first port (default 8120)")
    p.add_argument("--patience", type=float, default=1.0, help="multiplies every timeout, for a slow machine")
    args = p.parse_args()
    if not math.isfinite(args.patience) or args.patience <= 0:
        p.error("--patience must be finite and positive")

    chosen = [
        t for t in sorted(bench.TESTS, key=lambda t: t[1])
        if (not args.names or any(fnmatch.fnmatch(t[0], n) for n in args.names))
        and not (args.today and t[1]) and not (args.new and not t[1])
    ]
    if args.list:
        for name, new, f in chosen:
            print(f"{'new  ' if new else 'today'} {name:32} {(f.__doc__ or '').strip().splitlines()[0]}")
        return 0
    if not chosen:
        print("No test has that name; --list shows them.")
        return 2
    args.vein = args.vein.resolve()
    if not args.vein.is_file():
        print(f"There is no binary at {args.vein}; build it or pass --vein.")
        return 2

    bench.ISOLATED = isolate()

    todo = queue.SimpleQueue()
    for t in chosen:
        todo.put(t)
    lock, stopping, failed, begun = threading.Lock(), threading.Event(), [], time.monotonic()

    completed = 0

    def worker(port):
        nonlocal completed
        while not stopping.is_set():
            try:
                name, new, function = todo.get_nowait()
            except queue.Empty:
                return
            start = time.monotonic()
            wrong, screens = run_one(name, function, args, port)
            if stopping.is_set():
                return
            with lock:
                completed += 1
                print(f"{'FAIL' if wrong else 'pass'}  {name}  ({time.monotonic() - start:.1f} s)", flush=True)
                if wrong:
                    failed.append((name, new))
                    print("      " + wrong.strip().replace("\n", "\n      "))
                    if screens:
                        print("      " + "-" * 60 + "\n      " + screens.rstrip().replace("\n", "\n      "))
                    print(flush=True)

    signal.signal(signal.SIGTERM, signal.default_int_handler)
    # A session that never ends keeps the server, and so its socket, until the end.
    bench.tmux("new-session", "-d", "-s", "keeper", "sleep infinity")
    threads = [threading.Thread(target=worker, args=(args.port + 2 * i,)) for i in range(max(1, min(args.jobs, 5)))]
    try:
        for t in threads:
            t.start()
        for t in threads:
            t.join()
    except KeyboardInterrupt:
        stopping.set()
        # Without its processes a test fails at its next step, and then cleans up as always.
        for b in list(open_now):
            b.kill_all()
        for t in threads:
            t.join()
        print("Interrupted.")
        return 130
    finally:
        bench.shut_down()
    old = [n for n, new in failed if not new]
    print(f"\n{completed - len(failed)} of {len(chosen)} passed in {time.monotonic() - begun:.0f} s.")
    if completed != len(chosen):
        print(f"{len(chosen) - completed} tests did not finish.")
        return 1
    if old:
        print(f"Broken, though it worked before: {', '.join(old)}")
    if len(failed) > len(old):
        print(f"New behaviour that is missing or wrong: {', '.join(n for n, new in failed if new)}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
