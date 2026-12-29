#!/usr/bin/env python3
"""A stand-in for stumf-pipe with the same words, for tests on a computer without the real one: no encryption, only this computer. An id is a fingerprint of the key."""
import hashlib
import os
import signal
import socket
import stat
import sys
import threading
import time
from pathlib import Path

more = [x for x in sys.argv[2:] if x != "--relay-only"]                  # here everything goes over this computer anyway
a = dict(zip(more[::2], more[1::2]))
me = hashlib.sha256(Path(a["--key"]).read_bytes()).hexdigest()
F = Path(os.environ.get("STUMF_PIPE_TEST_FOLDER", "/tmp"))


def say(t):
    print(t, file=sys.stderr, flush=True)


def pour(x, y):
    try:
        while b := x.recv(65536):
            y.sendall(b)
        y.shutdown(socket.SHUT_WR)
    except OSError:
        for s in (x, y):
            try:
                s.shutdown(socket.SHUT_RDWR)                                # also for the other thread, which waits at it
            except OSError:
                pass
            s.close()


def both(x, y):
    threading.Thread(target=pour, args=(x, y), daemon=True).start()
    pour(y, x)


def came(c):
    if sys.argv[1] == "listen":
        who = b""
        while len(who) < 64:
            b = c.recv(64 - len(who))
            if not b:
                return
            who += b
        if a.get("--allow") not in (None, who.decode()):
            return c.close()
        h, p = a["--to"].split(":")
        both(c, socket.create_connection((h, int(p))))
    else:
        to = a.get("--id") or ""
        while not a.get("--id") and not to.endswith("\n"):                 # without --id a connection says first which PC it wants
            b = c.recv(1)
            if not b or len(to) > 64:
                return c.close()
            to += b.decode("latin-1")
        try:
            s = socket.create_connection(("127.0.0.1", int((F / to.strip()).read_text())), 5)
        except (OSError, ValueError):
            return c.close()
        s.settimeout(None)
        s.sendall(me.encode())
        both(c, s)


if sys.argv[1] == "id":
    print(me)
    sys.exit()
signal.signal(signal.SIGTERM, lambda *_: os._exit(0))
door = socket.create_server(("127.0.0.1", 0))
if sys.argv[1] == "listen":
    (F / me).write_text(str(door.getsockname()[1]))
    say("ready")
else:
    say(f"open at 127.0.0.1:{door.getsockname()[1]}")
if stat.S_ISFIFO(os.fstat(0).st_mode):
    threading.Thread(target=lambda: (sys.stdin.read(), os._exit(0)), daemon=True).start()
while True:
    c, _ = door.accept()
    threading.Thread(target=came, args=(c,), daemon=True).start()
    time.sleep(0)
