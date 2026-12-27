"""The owner's home, for the test of "Connect to my STUMF": a stand-in STUMF behind HTTPS on this computer's Tailscale name, and his phone, that lets the
laptop in. Used by lab/t_home.sh with a tailnet of its own (headscale).   sudo python3 lab/home_side.py HEADSCALE CONFIG CERT KEY LOG"""
import http.server
import io
import json
import ssl
import subprocess
import sys
import tarfile
import threading
import time
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parents[1] / "tests")]
from test_home import Him  # noqa: E402

HS, CONF, CERT, KEY, LOG = sys.argv[1:6]
PAIR = (sys.argv[6:] or [""])[0]                                 # the STUMF OS his version names as its pair
DESK = '''"""A stand-in for STUMF's desktop."""
import sys
from PySide6.QtWidgets import QApplication, QLabel
def main():                      # --desktop
    a = QApplication(sys.argv); a.setDesktopFileName("stumf-desktop")
    w = QLabel("His own desktop, from the PC at home"); w.setStyleSheet("background:#04111a;color:#7fecff;font-size:40px;padding:80px"); w.showFullScreen()
    return a.exec()
'''


def program(news=""):
    """What STUMF at home hands out as his program (core/oscode.py): the stand-in for him with a desktop."""
    here = Path(__file__).resolve().parent / "standin"
    f = {"stumf.py": (here / "stumf.py").read_text(), "launcher.py": "", "native/__init__.py": "", "native/app.py": DESK, "native/__main__.py": "import sys\nfrom .app import main\nsys.exit(main())\n",
         "release/contract.json": (here / "release/contract.json").read_text(), "release/pair.json": json.dumps({"pair": "lab" + news, "os": {"commit": PAIR}}), "NEWS": news}
    o = io.BytesIO()
    with tarfile.open(fileobj=o, mode="w:gz") as t:
        for n, x in f.items():
            i = tarfile.TarInfo(n)
            i.size = len(x.encode())
            t.addfile(i, io.BytesIO(x.encode()))
    return o.getvalue()


Him.code = ("1" * 40, program())
HELPER = '''"""A stand-in for STUMF's helper: asks /api/node/poll for work."""
import json, os, subprocess, time, urllib.request
c = json.load(open(os.path.expanduser("~/.config/stumf-node/node.json")))
def call(p, d):
    r = urllib.request.Request(c["server"] + p, json.dumps(d).encode(), {"Content-Type": "application/json", "X-Node-Token": c["token"]})
    return json.load(urllib.request.urlopen(r, timeout=30))
while True:
    try:
        for j in call("/api/node/poll", {})["jobs"]:
            r = subprocess.run(j["do"], shell=True, capture_output=True, text=True, timeout=60, env={**os.environ, "WAYLAND_DISPLAY": "wayland-0"})
            call("/api/node/result", {"id": j["id"], "out": r.stdout + r.stderr, "code": r.returncode})
    except OSError:
        time.sleep(1)
    time.sleep(.3)
'''
jobs, results, nodes = [], {}, []


def log(*a):
    with open(LOG, "a") as f:
        print(round(time.time()), *a, file=f, flush=True)


class Home(Him):
    def go(self):
        p = self.path.split("?")[0]
        if p.startswith("/api/node") or p == "/node/stumf_node.py":
            n = int(self.headers.get("Content-Length") or 0)
            a = json.loads(self.rfile.read(n) or b"{}") if n else {}
            if p == "/node/stumf_node.py":
                b = HELPER.encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                return self.wfile.write(b)
            if p == "/api/nodes" and a.get("action") == "add":
                return self.say({"code": "ab-cd"})
            if p == "/api/nodes" and a.get("action") == "remove":
                nodes.clear()
                log("helper gone")
                return self.say({"success": True})
            if p == "/api/node/pair":
                nodes.append("n1")
                return self.say({"success": True, "id": "n1", "token": "T"} if a.get("code") == "ab-cd" else {"error": "wrong code"})
            if self.headers.get("X-Node-Token") != "T" or not nodes:
                return self.say({"error": "unknown device"}, 401)
            if p == "/api/node/poll":
                got, jobs[:] = list(jobs), []
                return self.say({"jobs": got})
            results[a["id"]] = a
            return self.say({"ok": True})
        if p == "/api/devices/remove":
            log("laptop gone")
            Him.devices = []
        r = super().go()
        if p == "/api/auth/login" and Him.pend.get("p1") == "waiting":
            Him.devices = [{"id": "me", "name": "Linux PC", "this": True}, {"id": "ph", "name": "iPhone"}]
        return r

    do_GET = do_POST = go


class Side(http.server.BaseHTTPRequestHandler):
    """What the owner does on his phone, and what the test asks about home."""

    def log_message(self, *_a):
        pass

    def do_GET(self):
        w = self.path.strip("/").split("/", 1)
        out = ""
        if w[0] == "register":                              # he signs the laptop in to his Tailscale
            out = subprocess.run([HS, "-c", CONF, "nodes", "register", "--user", "owner", "--key", w[1].rsplit("/", 1)[-1]], capture_output=True, text=True).stdout
        elif w[0] == "yes":                                 # he lets the laptop in to STUMF
            Him.pend["p1"] = "yes"
        elif w[0] == "do":
            from urllib.parse import unquote
            i = str(time.time())
            jobs.append({"id": i, "do": unquote(w[1])})
            for _ in range(100):
                if i in results:
                    break
                time.sleep(.2)
            out = json.dumps(results.get(i, "no answer"))
        elif w[0] == "seen":
            out = json.dumps([x[:2] for x in Him.seen][-60:])
        elif w[0] == "newer":                               # he was updated at home
            Him.code = ("2" * 40, program("newer"))
        elif w[0] == "ca":
            out = Path(CERT).read_text()
        b = out.encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)


s = http.server.ThreadingHTTPServer(("127.0.0.1", 443), Home)
s.daemon_threads = True
c = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
c.load_cert_chain(CERT, KEY)
s.socket = c.wrap_socket(s.socket, server_side=True)
threading.Thread(target=s.serve_forever, daemon=True).start()
log("home is up")
http.server.ThreadingHTTPServer(("0.0.0.0", 18999), Side).serve_forever()
