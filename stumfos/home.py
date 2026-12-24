"""The owner's own STUMF, on this laptop: the desktop started from the stick shows the one STUMF that runs on his PC at home, over Tailscale.

  * he signs this laptop in to Tailscale himself, on his phone or on this screen, then gives STUMF's own passcode and lets the laptop in on his phone,
    exactly like any new device. Nothing of that is kept: the Tailscale sign-in lives in memory (live.py), STUMF's in the memory of one program.
  * a small door on this laptop (127.0.0.1, the port STUMF always has) hands every request on to his STUMF. So the desktop, the pages and the browser are
    the same as at home. One STUMF, one memory: the stick's own STUMF is stopped while the door is open.
  * what is about the laptop itself (its network, sound, files, programs) is answered here, never by the PC at home.
  * STUMF's own helper for other computers (node/stumf_node.py) runs here without any way to become root, so he can open things and look here when asked.

`stumf-os home` says how it stands, `stumf-os home off` ends it: the laptop is signed out of STUMF and of Tailscale, and the stick's own STUMF is back."""
from __future__ import annotations

import http.client
import json
import os
import re
import signal
import socket
import ssl
import subprocess
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from .common import INSTALL, Stop, read_json, run, settings, write_text

NAME, LAPTOP = "STUMF OS laptop", "stumf-os-laptop"
AGENT = "Mozilla/5.0 (X11; Linux x86_64) STUMF-OS"
DOOR, HELPER, END = "stumf-home.service", "stumf-home-helper.service", "stumf-home-end.service"
OLDER = "The STUMF on your PC at home is older and doesn't have this part yet. It comes with STUMF OS."
NOT_HERE = "Updating or repairing the STUMF at home is done on his own PC, not from a laptop that is only visiting."
MINE = "/api/os/pc/"                      # about the PC in front of him: answered by the V3 on this laptop
HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailer", "transfer-encoding", "upgrade"}
AWAY = "Your STUMF at home can't be reached right now. The PC may be off, or this laptop is offline. This tries again by itself."


def mem() -> Path:
    """Only in memory, only for this account: gone when the laptop is switched off."""
    p = Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}") / "stumf-home"
    p.mkdir(mode=0o700, parents=True, exist_ok=True)
    return p


def keep(d: Dict[str, Any]) -> None:
    t = mem() / "at.new"
    fd = os.open(t, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(d, f)
    t.replace(mem() / "at.json")


def kept() -> Dict[str, Any]:
    d = read_json(mem() / "at.json", {})
    return d if isinstance(d, dict) else {}


def port() -> int:
    try:
        return int((read_json(Path.home() / ".stumf/config.json", {}) or {}).get("port") or 8888)
    except (TypeError, ValueError, AttributeError):
        return 8888


# ---- Tailscale -----------------------------------------------------------------------------------------------------------------------------------------
def tail() -> Dict[str, Any]:
    r = run("tailscale", "status", "--json", timeout=15)
    try:
        d = json.loads(r.stdout)
    except ValueError:
        d = None
    return d if isinstance(d, dict) else {}


def ready() -> int:
    """As root, on the stick only: Tailscale keeps its keys in memory, so the laptop leaves his network by itself after it was switched off, and it
    stays up a moment longer than his session, so STUMF hears that the laptop is gone."""
    from . import live
    if live.is_live():
        write_text("/run/systemd/system/tailscaled.service.d/stick.conf", "[Unit]\nBefore=user@1000.service\n[Service]\nExecStart=\n"
                   "ExecStart=/usr/bin/tailscaled --state=mem: --statedir=/run/tailscale-stick --socket=/run/tailscale/tailscaled.sock --port=${PORT}\n")
        run("systemctl", "daemon-reload")
        return run("systemctl", "restart", "tailscaled", timeout=40).returncode
    return run("systemctl", "start", "tailscaled", timeout=40).returncode


def pcs(t: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The other computers of his Tailscale: name, full name, address. Phones and tablets run no STUMF."""
    out = []
    for x in (t.get("Peer") or {}).values():
        ip = next((i for i in x.get("TailscaleIPs") or [] if ":" not in i), "")
        dns = str(x.get("DNSName") or "").rstrip(".")
        if ip and dns and str(x.get("OS") or "").lower() not in ("ios", "android", "tvos") and not dns.startswith(LAPTOP):
            out.append({"name": dns.split(".")[0], "dns": dns, "ip": ip, "online": bool(x.get("Online"))})
    return sorted(out, key=lambda x: (not x["online"], x["name"]))


class Wire(http.client.HTTPSConnection):
    """To one PC of his tailnet: by its address there, with the certificate checked against its full name."""

    def __init__(self, at: Dict[str, Any], timeout: float = 60):
        super().__init__(at["dns"], int(at.get("port") or 443), timeout=timeout, context=ssl.create_default_context())
        self.ip = at["ip"]

    def connect(self) -> None:
        s = socket.create_connection((self.ip, self.port), min(self.timeout or 12, 12))
        s.settimeout(self.timeout)
        s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.sock = self._context.wrap_socket(s, server_hostname=self.host)


class Plain(http.client.HTTPConnection):
    """The same without a certificate of its own, for a PC where STUMF listens on his port himself. Tailscale has already checked which PC this is and
    nobody between can read along: its addresses belong to one key each."""

    def __init__(self, at: Dict[str, Any], timeout: float = 60):
        super().__init__(at["dns"], int(at["port"]), timeout=timeout)
        self.ip = at["ip"]

    def connect(self) -> None:
        self.sock = socket.create_connection((self.ip, self.port), min(self.timeout or 12, 12))
        self.sock.settimeout(self.timeout)
        self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)


def wire(at: Dict[str, Any], timeout: float = 60) -> http.client.HTTPConnection:
    return Plain(at, timeout) if at.get("plain") else Wire(at, timeout)


def talk(at: Dict[str, Any], path: str, body: Any = None, cookie: str = "", timeout: float = 25) -> Tuple[Dict[str, Any], str]:
    """One question to his STUMF: (the answer, the sign-in he gave or '')."""
    c = wire(at, timeout)
    try:
        h = {"User-Agent": AGENT, "Accept": "application/json", **({"Content-Type": "application/json"} if body is not None else {}), **({"Cookie": f"stumf_session={cookie}"} if cookie else {})}
        c.request("POST" if body is not None else "GET", path, None if body is None else json.dumps(body).encode(), h)
        r = c.getresponse()
        blob = r.read(4_000_000)
        try:
            d = json.loads(blob or b"{}")
        except ValueError:
            d = {}
        if not isinstance(d, dict):
            d = {}
        if r.status >= 400 and not d.get("error"):
            d["error"] = f"STUMF answered with an error ({r.status})."
        got = next((m[1] for x in r.headers.get_all("Set-Cookie") or [] for m in [re.match(r"stumf_session=([^;]+)", x)] if m), "")
        return d, got
    finally:
        c.close()


def is_stumf(at: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Him, on this PC of the tailnet, or None and why in at["why"]. His iPhone's address first (HTTPS), then his own port."""
    return _him(at) or (_him({**at, "plain": True, "port": 8888}) if at.get("why") != "it took too long" else None)


def _him(at: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    try:
        d, _ = talk(at, "/api/ping", timeout=9)
    except ssl.SSLCertVerificationError:
        at["why"] = "its certificate is for another PC"
        return None
    except TimeoutError:
        at["why"] = "it took too long"
        return None
    except (OSError, http.client.HTTPException) as e:
        at["why"] = "nothing answers there" if isinstance(e, ConnectionRefusedError) else f"{type(e).__name__}: {e}"[:120]
        return None
    if d.get("ok") is True and "version" in d:
        return {**at, "version": str(d.get("version") or "")}
    at["why"] = "something else answers there"
    return None


def look(L: List[Dict[str, Any]], tries: int = 3) -> List[Dict[str, Any]]:
    """The first word between two computers of a tailnet can take a while: one that took too long is asked again."""
    from concurrent.futures import ThreadPoolExecutor
    found: List[Dict[str, Any]] = []
    left = [x for x in L if x["online"]][:24]
    for n in range(tries):
        if not left:
            break
        with ThreadPoolExecutor(12) as p:
            found += [x for x in p.map(is_stumf, left) if x]
        if found:
            break
        left = [x for x in left if "too long" in x.get("why", "") or n == 0]
        time.sleep(1.5 if n + 1 < tries and left else 0)
    return found


# ---- the talk with the window (home_ui.Home) ------------------------------------------------------------------------------------------------------------
def tell(**d: Any) -> None:
    sys.stdout.write("\x01" + json.dumps(d) + "\n")
    sys.stdout.flush()


def heard() -> Any:
    ln = sys.stdin.readline()
    if not ln:
        raise Stop("Nothing was changed.")
    return json.loads(ln)


def sign_in() -> Dict[str, Any]:
    """Tailscale: it gives an address where he signs this laptop in. On his phone it's one picture and one tap."""
    t = tail()
    if t.get("BackendState") == "Running":
        return t
    run("sudo", "stumf-os", "home", "ready", timeout=60)
    own = str(settings()["tailscale_server"])
    p = subprocess.Popen(["sudo", "tailscale", "up", "--reset", "--qr", "--qr-format=large", f"--operator={os.environ.get('USER') or 'stumf'}", f"--hostname={LAPTOP}", *([f"--login-server={own}"] if own else [])],
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, text=True, errors="replace")
    said: List[str] = []
    threading.Thread(target=lambda: [said.append(x.rstrip("\n")) for x in p.stdout or ()], daemon=True).start()
    shown, asked = "", False
    try:
        while True:
            t = tail()
            if t.get("BackendState") == "Running":
                return t
            if t.get("BackendState") == "NeedsMachineAuth" and not asked:      # his network only lets in computers he approves one by one
                asked = True
                tell(k="busy", t="Approve this laptop in Tailscale", s="Your Tailscale asks before a new computer comes in. Open its Machines page on your phone and approve stumf-os-laptop.")
            if p.poll() not in (None, 0):
                raise Stop("Tailscale couldn't start its sign-in: " + (" ".join(x for x in said if x and "█" not in x)[-200:] or "it gave no reason") + ". Is this laptop on the internet?")
            url = str(t.get("AuthURL") or "") or next((m[0] for x in said for m in [re.search(r"https://\S+", x)] if m), "")
            if url and url != shown and (qr(said) or p.poll() is not None or shown):
                shown = url
                tell(k="ask", kind="tail", url=url, qr=qr(said))
            time.sleep(1)
    finally:
        try:                                     # it ends by itself a moment after the sign-in
            p.wait(5 if t.get("BackendState") == "Running" else .1)
        except subprocess.TimeoutExpired:        # it runs as root, so only root can end it
            run("sudo", "pkill", "-f", "[t]ailscale up --reset", timeout=10)


def qr(said: List[str]) -> List[str]:
    """The picture Tailscale draws in letters, as rows of 0 and 1 (1 = dark). [] until it's whole."""
    L = [x for x in said if x and set(x) <= set("█ \x1b[0123456789;m")]
    L = [re.sub(r"\x1b\[[0-9;]*m", "", x) for x in L]
    L = [x for x in L if x.strip()]
    if len(L) < 21:
        return []
    w = max(len(x) for x in L)
    rows = [x.ljust(w)[::2] for x in L]                      # every square is two letters wide; Tailscale draws the light ones
    return ["".join("0" if c == "█" else "1" for c in x) for x in rows] if len({len(x) for x in rows}) == 1 else []


def window() -> int:
    """The steps, for the window: Tailscale, the PC, STUMF's passcode, his phone's yes, and the door opens."""
    signal.signal(signal.SIGTERM, lambda *_a: sys.exit(1))      # the window was closed on the way: what was begun is put away
    try:
        if kept().get("cookie"):
            tell(k="ask", kind="on", **state())
            if heard() == "off":
                tell(k="busy", t="Signing this laptop out", s="Your STUMF at home stays as he is.")
                off()
                tell(k="done", t="This laptop is signed out of your STUMF and of Tailscale. The STUMF on the stick is back in a moment.", off=True)
            return 0
        tell(k="busy", t="Starting Tailscale", s="This laptop joins your own network. Nothing is written to the stick.")
        t = sign_in()
        at = None
        while at is None:
            tell(k="busy", t="Looking for your STUMF", s="On every PC of your Tailscale that is on.")
            seen = pcs(t)
            L = look(seen)
            if len(L) == 1:
                at = L[0]
                break
            tell(k="ask", kind="which", found=L, on=[f"{x['name']} ({x['why']})" if x.get("why") else x["name"] for x in seen if x["online"]], off=[x["name"] for x in seen if not x["online"]])
            a = heard()
            at = next((x for x in L if x["dns"] == a), None)
            t = tail()
        why = ""
        while True:
            tell(k="ask", kind="pass", pc=at["name"], why=why)
            word = str(heard() or "")
            if not word:
                raise Stop("Nothing was changed.")
            tell(k="busy", t="Signing in", s=f"STUMF on {at['name']} checks the passcode.")
            try:
                d, cookie = talk(at, "/api/auth/login", {"passcode": word})
            except (OSError, http.client.HTTPException):
                d, cookie = {"error": AWAY}, ""
            word = ""
            if d.get("pending"):
                tell(k="ask", kind="phone", code=str(d.get("code") or ""), pc=at["name"])
                cookie, d = wait_yes(at, str(d["pending"]))
            if cookie:
                break
            why = str(d.get("error") or "STUMF didn't let this laptop in.")
        tell(k="busy", t="Opening your STUMF", s="The STUMF on the stick stops, so there is only one.")
        on(at, cookie)
        tell(k="done", t=f"This laptop now shows your real STUMF, on {at['name']}. When you switch it off, nothing of him stays on the laptop or the stick.", v3=bool((read_json(INSTALL, {}) or {}).get("v3")), port=port())
        return 0
    except Stop as e:
        tell(k="stop", t=str(e))
        return 1


def wait_yes(at: Dict[str, Any], pid: str) -> Tuple[str, Dict[str, Any]]:
    end = time.time() + 600
    while time.time() < end:
        time.sleep(2)
        try:
            d, cookie = talk(at, "/api/auth/poll", {"id": pid})
        except (OSError, http.client.HTTPException):
            continue
        if cookie:
            return cookie, {}
        if d.get("status") in ("denied", "expired"):
            return "", {"error": "Your phone said no." if d["status"] == "denied" else "Nobody let the laptop in within 10 minutes. Try once more."}
    return "", {"error": "Nobody let the laptop in within 10 minutes. Try once more."}


# ---- on and off ------------------------------------------------------------------------------------------------------------------------------------------
def sysd(*a: str) -> int:
    return run("systemctl", "--user", *a, timeout=60).returncode


def on(at: Dict[str, Any], cookie: str) -> None:
    keep({"at": at, "cookie": cookie, "since": int(time.time())})
    try:                                        # his list of devices shows what this is, and what an earlier evening left there goes
        d, _ = talk(at, "/api/devices", {}, cookie)
        for x in d.get("devices") or []:
            if x.get("this"):
                talk(at, "/api/devices/rename", {"id": x.get("id"), "name": NAME}, cookie)
            elif x.get("name") == NAME:
                talk(at, "/api/devices/remove", {"id": x.get("id")}, cookie)
    except (OSError, http.client.HTTPException):
        pass
    sysd("start", END)
    sysd("stop", "stumf.service")
    if sysd("restart", DOOR):
        off()
        raise Stop("The door to your STUMF couldn't be opened on this laptop. The STUMF on the stick is back.")
    for _ in range(40):
        try:
            socket.create_connection(("127.0.0.1", port()), 1).close()
            break
        except OSError:
            time.sleep(.25)
    try:
        helper(at, cookie)
    except (OSError, http.client.HTTPException, Stop):
        pass                                     # he is still whole without it: only "do it on this laptop" is missing, and `state` says so


def helper(at: Dict[str, Any], cookie: str) -> None:
    """STUMF's own helper for the owner's other computers, given by his STUMF himself and paired with a code that works once."""
    code = str(talk(at, "/api/nodes", {"action": "add"}, cookie)[0].get("code") or "")
    c = wire(at, 25)
    try:
        c.request("GET", "/node/stumf_node.py", headers={"User-Agent": AGENT, "Cookie": f"stumf_session={cookie}"})
        r = c.getresponse()
        blob = r.read(2_000_000)
    finally:
        c.close()
    if not code or r.status != 200 or b"/api/node/poll" not in blob:
        raise Stop("Your STUMF has no helper for other computers.")
    d, _ = talk(at, "/api/node/pair", {"code": code, "name": NAME, "info": {}})
    if not d.get("token"):
        raise Stop(str(d.get("error") or "The helper wasn't let in."))
    (mem() / "stumf_node.py").write_bytes(blob)
    f = Path.home() / ".config/stumf-node/node.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(f, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as o:
        json.dump({"server": f"http://127.0.0.1:{port()}", "token": d["token"], "id": d.get("id")}, o)
    keep({**kept(), "node": d.get("id")})
    sysd("restart", HELPER)


def leave() -> None:
    """His STUMF forgets this laptop. Best effort: the laptop may already be offline."""
    k = kept()
    at, cookie = k.get("at"), k.get("cookie") or ""
    if at and cookie:
        try:
            if k.get("node"):
                talk(at, "/api/nodes", {"action": "remove", "device": k["node"]}, cookie, timeout=4)
            for x in talk(at, "/api/devices", {}, cookie, timeout=4)[0].get("devices") or []:
                if x.get("this"):
                    talk(at, "/api/devices/remove", {"id": x.get("id")}, cookie, timeout=4)
        except (OSError, http.client.HTTPException):
            pass
    (mem() / "at.json").unlink(missing_ok=True)
    (Path.home() / ".config/stumf-node/node.json").unlink(missing_ok=True)


def off() -> int:
    sysd("stop", HELPER)
    sysd("stop", DOOR)
    sysd("stop", END)                             # its last act is leave(), also when the laptop is switched off
    leave()
    run("sudo", "tailscale", "logout", timeout=20)
    if (read_json(INSTALL, {}) or {}).get("v3"):
        sysd("--no-block", "start", "stumf.service")
    return 0


def state() -> Dict[str, Any]:
    k = kept()
    if not k.get("cookie"):
        return {"on": False}
    at, there = k["at"], False
    try:
        d, _ = talk(at, "/api/auth/status", None, k["cookie"], timeout=8)
        there, let = True, bool(d.get("authed"))
    except (OSError, http.client.HTTPException):
        let = False
    return {"on": True, "pc": at["name"], "version": at.get("version") or "", "there": there, "let": let, "helper": sysd("is-active", "--quiet", HELPER) == 0}


# ---- the door --------------------------------------------------------------------------------------------------------------------------------------------
def loopback(host: str) -> bool:
    return bool(re.fullmatch(r"(127\.0\.0\.1|localhost|\[::1\])(:\d+)?", (host or "").strip().lower()))


class Door(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "STUMF-OS"
    at: Dict[str, Any] = {}
    cookie = ""
    here: Optional[Callable[..., Any]] = None     # answers what is about this laptop

    def log_message(self, *_a: Any) -> None:
        pass

    def setup(self) -> None:
        super().setup()
        self.up: Optional[http.client.HTTPConnection] = None
        self.connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)

    def finish(self) -> None:
        self.drop()
        try:
            super().finish()
        except OSError:
            pass

    def drop(self) -> None:
        if self.up is not None:
            self.up.close()
            self.up = None

    def send_json(self, d: Any, status: int = 200) -> None:
        b = json.dumps(d).encode()
        self.send_response(status)
        for k, v in (("Content-Type", "application/json"), ("Content-Length", str(len(b))), ("Cache-Control", "no-store")):
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(b)

    def mine(self, body: bytes) -> bool:
        u = urllib.parse.urlparse(self.path)
        if not u.path.startswith(MINE):
            return False
        try:
            if self.here is None or not type(self).here(self, self.command, u.path, urllib.parse.parse_qs(u.query), body):
                self.send_json({"error": "This page is about the PC in front of you, and STUMF V3 isn't on the stick to show it."}, 404)
        except (BrokenPipeError, ConnectionResetError):
            raise
        except Exception as e:
            self.send_json({"error": f"{type(e).__name__}: {str(e)[:200]}"}, 500)
        return True

    def go(self) -> None:
        o = self.headers.get("Origin")
        n = int(self.headers.get("Content-Length") or 0)
        # only this laptop's own programs and STUMF's own pages: a website in the browser can't knock here
        if not loopback(self.headers.get("Host") or "") or (o and not loopback(urllib.parse.urlparse(o).netloc)) or self.headers.get("Sec-Fetch-Site") == "cross-site" and (self.command != "GET" or self.headers.get("Sec-Fetch-Mode") != "navigate"):
            self.close_connection = True
            return self.send_json({"error": "refused"}, 403)
        if n > 64_000_000 or self.headers.get("Transfer-Encoding"):
            self.close_connection = True
            return self.send_json({"error": "That's too big to send over."}, 413)
        body = self.rfile.read(n) if n else b""
        if self.mine(body):
            return None
        if self.command != "GET" and re.match(r"/api/(updater|update|repair)\b", self.path):
            return self.send_json({"error": NOT_HERE}, 403)
        h = {k: v for k, v in self.headers.items() if k.lower() not in HOP | {"host", "cookie", "origin", "referer", "content-length", "authorization", "forwarded", "x-real-ip"} and not k.lower().startswith(("x-forwarded", "tailscale-", "sec-fetch"))}
        h["Cookie"] = f"stumf_session={self.cookie}"
        h["User-Agent"] = AGENT
        if n or self.command == "POST":
            h["Content-Length"] = str(n)
        events = self.path.split("?")[0] == "/api/events"
        for again in (0, 1):
            fresh = self.up is None
            try:
                if self.up is None:
                    self.up = wire(self.at, 45 if events else 180)
                self.up.request(self.command, self.path, body or None, h)
                r = self.up.getresponse()
                break
            except (OSError, http.client.HTTPException) as e:
                self.drop()
                # a connection kept from before that his PC had already closed: once more, unless STUMF may have read a POST
                if not again and not fresh and (self.command != "POST" or isinstance(e, (BrokenPipeError, http.client.RemoteDisconnected))):
                    continue
                return self.send_json({"error": AWAY, "offline": True}, 503)
        self.answer(r)

    def answer(self, r: http.client.HTTPResponse) -> None:
        if r.status == 404 and self.path.startswith("/api/") and self.command != "HEAD" and not r.getheader("Content-Encoding"):
            b = r.read()
            try:
                d = json.loads(b)
            except ValueError:
                d = None
            return self.send_json({"error": OLDER} if not isinstance(d, dict) or str(d.get("error") or "not found").lower() in ("not found", "unknown") else d, 404)
        size = r.getheader("Content-Length")
        empty = self.command == "HEAD" or r.status in (204, 304)
        self.send_response(r.status)
        for k, v in r.getheaders():
            if k.lower() not in HOP | {"set-cookie", "strict-transport-security", "server", "date"}:
                self.send_header(k, v)
        whole = empty or size is not None
        if not whole:
            self.close_connection = True          # as long as it lasts: a live stream, a camera picture
            self.send_header("Connection", "close")
        self.end_headers()
        if empty:
            r.read()
            return
        try:
            while True:
                b = r.read1(65536)
                if not b:
                    break
                self.wfile.write(b)
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True
            self.drop()
            return
        except (OSError, http.client.HTTPException):
            self.close_connection = True          # cut off on the way: the reader sees that it isn't whole
            self.drop()
            return
        if not whole or r.will_close:
            self.drop()

    do_GET = do_POST = do_HEAD = do_PUT = do_DELETE = do_OPTIONS = go


def this_pc() -> Optional[Callable[..., Any]]:
    """The V3 on the stick answers for the laptop it runs on: its own code for the PC's pages, without its server."""
    d = str((read_json(INSTALL, {}) or {}).get("v3_dir") or "")
    if not d or not os.path.isfile(d + "/core/v3routes/ospc.py"):
        return None
    sys.path.insert(0, d)
    try:
        from core.v3hooks import NOT_MINE  # type: ignore
        from core.v3routes import ospc  # type: ignore
    except Exception as e:
        print(f"This laptop's own pages can't be loaded: {type(e).__name__}: {e}", file=sys.stderr)
        return None

    def answer(h: Any, verb: str, p: str, q: Dict[str, Any], body: bytes) -> bool:
        if verb == "POST":
            a = json.loads(body or b"{}")
            return ospc.handle_post(h, None, p, a if isinstance(a, dict) else {}) is not NOT_MINE
        return ospc.handle_get(h, None, p, q) is not NOT_MINE
    return answer


class Many(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 64

    def handle_error(self, *_a: Any) -> None:
        if not isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError, ssl.SSLError)):
            super().handle_error(*_a)


def serve() -> int:
    k = kept()
    if not k.get("cookie"):
        raise Stop("This laptop isn't signed in to a STUMF.")
    Door.at, Door.cookie = k["at"], k["cookie"]
    here = this_pc()
    Door.here = staticmethod(here) if here else None  # type: ignore[assignment]
    s = None
    for _ in range(60):                            # the stick's own STUMF may still be letting go of the port
        try:
            s = Many(("127.0.0.1", port()), Door)
            break
        except OSError:
            time.sleep(.5)
    if s is None:
        raise Stop(f"Port {port()} is taken on this laptop.")
    signal.signal(signal.SIGTERM, lambda *_a: threading.Thread(target=s.shutdown, daemon=True).start())
    s.serve_forever(.3)
    return 0


def main(a: List[str] = ()) -> int:
    do = a[0] if a else ""
    if do == "--window":
        return window()
    if do == "serve":
        return serve()
    if do == "look":
        L = pcs(tail())
        for x in look(L) or [x for x in L]:
            print(x["name"], x["ip"], "STUMF " + x["version"] if x.get("version") else x.get("why") or "off")
        return 0
    if do == "ready":
        return ready()
    if do == "leave":
        leave()
        return 0
    if do == "off":
        return off()
    s = state()
    print("The stick's own STUMF." if not s["on"] else f"Your STUMF on {s['pc']}, " + ("connected." if s["there"] and s["let"] else "but he doesn't answer right now." if not s["there"] else "but this laptop was signed out there."))
    return 0


