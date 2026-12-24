#!/usr/bin/env python3
"""Stands in for STUMF V3 on the public test machines, which can't see his private code. It keeps the same promises STUMF OS relies on
(release/contract.json in V3): the same addresses, a data folder, an updater that merges GitHub's version and restarts. Tests that use it
prove STUMF OS, never STUMF V3; the real V3 is tested on the finished image separately."""
import json
import os
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

VERSION = "9.0-standin"
APP = Path(__file__).resolve().parent
HOME = Path(os.environ.get("STUMF_HOME") or Path.home() / ".stumf")
BROKEN = (APP / "BROKEN").read_text().strip() if (APP / "BROKEN").exists() else ""
U = {"busy": False, "phase": "", "error": ""}


def git(*a):
    return subprocess.run(["git", "-C", str(APP), *a], capture_output=True, text=True).stdout.strip()


def apply():
    U.update(busy=True, phase="testing", error="")
    git("fetch", "-q", "origin")
    c = json.loads((HOME / "config.json").read_text())
    r = subprocess.run(["git", "-C", str(APP), "-c", "user.name=x", "-c", "user.email=x@x", "merge", "-q", "--no-edit", f"origin/{c.get('update_branch') or 'stable'}"], capture_output=True, text=True)
    if r.returncode:
        git("merge", "--abort")
        U.update(busy=False, phase="failed", error=r.stderr or r.stdout)
        return
    time.sleep(1)
    os._exit(0)          # the service manager starts the new version


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def say(self, d, code=200):
        b = json.dumps(d).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        p = self.path.split("?")[0]
        if BROKEN == "sick":
            return self.say({"error": "sick"}, 500)
        self.say({"/api/auth/status": {"local": True}, "/api/health": {"ok": True, "version": VERSION, "uptime": 1}, "/api/updater": {**U, "head": git("rev-parse", "HEAD"), "branch": "stable", "target": "stable", "behind": 0, "last": 0},
                  "/api/needs": {"counts": {}, "items": []}, "/api/estop": {"on": False}, "/api/events": {}}.get(p, {"error": "?"}))

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if self.path == "/api/updater/apply" and not U["busy"]:
            threading.Thread(target=apply, daemon=True).start()
        self.say({"ok": True})


if "--selftest" in sys.argv:
    print("SELFTEST OK")
    sys.exit(0)
if BROKEN == "crash":
    sys.exit("this version is broken on purpose")
HOME.mkdir(parents=True, exist_ok=True)
with open(HOME / "starts.log", "a") as f:
    f.write(f"{time.time():.0f} {os.uname().release} {'stumfos' if os.path.exists('/usr/lib/stumf-os') else 'fedora'}\n")
ThreadingHTTPServer(("127.0.0.1", 8888), H).serve_forever()
