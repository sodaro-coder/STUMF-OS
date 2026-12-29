"""A stand-in for this PC's AI (stumfos/brain.py) in the tests of lent power: it answers what the question tells it to, and can keep every processor busy."""
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

AT = Path(os.environ.get("STUMF_BRAIN_DIR", "/proc/none"))


def _probe():
    def can(f):
        try:
            f()
            return True
        except OSError:
            return False
    return {"uid": os.getuid(), "internet": can(lambda: socket.create_connection(("1.1.1.1", 443), 4).close()), "homes": can(lambda: os.listdir("/home")) and bool(os.listdir("/home")), "root": can(lambda: os.listdir("/root")),
            "write": can(lambda: open("/etc/x-stumf", "w").close()) or can(lambda: open("/var/tmp/../lib/x-stumf", "w").close()), "shadow": can(lambda: open("/etc/shadow").close()),
            "cgroup": Path("/proc/self/cgroup").read_text().strip()}


def state():
    here = (AT / "small.gguf").exists() or os.environ.get("STUMF_LEND_TEST_HAS") == "1"
    return {"id": "stand-in", "name": "Stand-in", "state": "ready" if here else "none", "tok_s": 20, "why": "", "folder": "/not/for/others"}


def ask(messages, max_tokens, schema=None, share=100):
    t0, d = time.time(), json.loads(messages[-1]["content"])
    if d.get("burn"):                                    # every processor, for so many seconds
        # on Windows sys.executable is the helper itself, so its Python's own python.exe does it
        python = str(next(Path(os.environ["LOCALAPPDATA"], "STUMF Power").glob("python-*/python.exe"))) if os.name == "nt" else sys.executable
        P = [subprocess.Popen([python, "-S", "-c", f"import time\nend = time.time() + {float(d['burn'])}\nwhile time.time() < end: pass"]) for _ in range(os.cpu_count())]
        [p.wait() for p in P]
    if d.get("probe"):                                   # what can be reached from in here (lab/lend_share.sh)
        return {"text": json.dumps(_probe()), "tokens": 1, "secs": 0}
    if d.get("fail"):
        raise RuntimeError("a fault with " + messages[-1]["content"])
    if d.get("sleep"):
        time.sleep(d["sleep"])
    return {"text": d.get("say", "") + f" share={share}", "tokens": 3, "secs": time.time() - t0}


def ready(progress):
    AT.mkdir(parents=True, exist_ok=True)
    for k in range(5):
        progress("Stand-in", k * 25)
        time.sleep(float(os.environ.get("STUMF_LEND_TEST_SLOW") or 0))
    (AT / "small.gguf").write_bytes(b"x" * 100)


def share(percent):
    return not (percent < 100 and os.environ.get("STUMF_LEND_TEST_BIG"))              # a model too big for the smaller share


def stop():
    pass
