"""The way to the owner's STUMF at home (stumfos/home.py): a stand-in for him behind HTTPS on this computer, and the real door in front of it."""
import http.client
import http.server
import json
import os
import ssl
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from stumfos import home

DNS = "beelink.home.test"


class Him(http.server.BaseHTTPRequestHandler):
    """What STUMF answers, as far as the door and the sign-in go."""
    protocol_version = "HTTP/1.1"
    seen: list = []
    pend: dict = {}
    devices: list = []

    def log_message(self, *_a):
        pass

    def say(self, d, status=200, **h):
        b = json.dumps(d).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        for k, v in h.items():
            self.send_header(k.replace("_", "-"), v)
        self.end_headers()
        self.wfile.write(b)

    def go(self):
        n = int(self.headers.get("Content-Length") or 0)
        a = json.loads(self.rfile.read(n) or b"{}") if n else {}
        self.seen.append((self.command, self.path, dict(self.headers), a))
        cookie, p = self.headers.get("Cookie") or "", self.path.split("?")[0]
        if p == "/api/ping":
            return self.say({"ok": True, "version": "7.0.0"})
        if p == "/api/auth/login":
            if a.get("passcode") != "2468":
                return self.say({"error": "Wrong passcode"}, 403)
            self.pend["p1"] = "waiting"
            return self.say({"pending": "p1", "code": "123456"})
        if p == "/api/auth/poll":
            return self.say({"status": "approved"}, Set_Cookie="stumf_session=SESSION; HttpOnly; Path=/") if self.pend.get(a.get("id")) == "yes" else self.say({"status": self.pend.get(a.get("id"), "expired")})
        if cookie != "stumf_session=SESSION" and p != "/api/auth/status":
            return self.say({"error": "locked"}, 401)
        if p == "/api/auth/status":
            return self.say({"authed": "SESSION" in cookie})
        if p == "/api/devices":
            return self.say({"devices": self.devices})
        if p in ("/api/devices/remove", "/api/devices/rename"):
            return self.say({"success": True})
        if p == "/api/events":
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Connection", "close")
            self.end_headers()
            for k in range(3):
                self.wfile.write(f"event: chat\ndata: {{\"n\": {k}}}\n\n".encode())
                self.wfile.flush()
                time.sleep(.25)
            self.close_connection = True
            return None
        if p == "/api/health":
            return self.say({"ok": True}, ETag='"x"', Set_Cookie="other=1", Strict_Transport_Security="max-age=1")
        if p == "/api/chat":
            return self.say({"got": a})
        return self.say({"error": "not found"}, 404)

    do_GET = do_POST = go


def serve_him(cert, key, port=0):
    s = http.server.ThreadingHTTPServer(("127.0.0.1", port), Him)
    s.daemon_threads = True
    c = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    c.load_cert_chain(cert, key)
    s.socket = c.wrap_socket(s.socket, server_side=True)
    threading.Thread(target=s.serve_forever, args=(.05,), daemon=True).start()
    return s


class AtHome(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.t = tempfile.TemporaryDirectory()
        d = Path(cls.t.name)
        cls.cert, cls.key = str(d / "c.pem"), str(d / "k.pem")
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-keyout", cls.key, "-out", cls.cert, "-subj", f"/CN={DNS}", "-addext", f"subjectAltName=DNS:{DNS}"],
                       check=True, capture_output=True)
        cls.env = mock.patch.dict(os.environ, {"SSL_CERT_FILE": cls.cert, "XDG_RUNTIME_DIR": str(d), "HOME": str(d)})
        cls.env.start()

    @classmethod
    def tearDownClass(cls):
        cls.env.stop()
        cls.t.cleanup()

    def setUp(self):
        Him.seen, Him.pend, Him.devices = [], {}, []
        self.him = serve_him(self.cert, self.key)
        self.at = {"name": "beelink", "dns": DNS, "ip": "127.0.0.1", "port": self.him.server_port}
        kind = type("D", (home.Door,), {"at": self.at, "cookie": "SESSION", "here": None})
        self.door = home.Many(("127.0.0.1", 0), kind)
        self.kind = kind
        threading.Thread(target=self.door.serve_forever, args=(.05,), daemon=True).start()

    def tearDown(self):
        for s in (self.door, self.him):
            s.shutdown()
            s.server_close()

    def ask(self, verb, path, body=None, con=None, **h):
        c = con or http.client.HTTPConnection("127.0.0.1", self.door.server_port, timeout=20)
        c.request(verb, path, None if body is None else json.dumps(body), {k.replace("_", "-"): v for k, v in h.items()})
        r = c.getresponse()
        return r, r.read()

    def test_every_request_goes_on_with_the_sign_in_and_without_what_gives_it_away(self):
        r, b = self.ask("GET", "/api/health", Cookie="stumf_session=WRONG", X_Forwarded_For="1.2.3.4", Tailscale_User_Login="someone")
        self.assertEqual((r.status, json.loads(b), r.getheader("ETag")), (200, {"ok": True}, '"x"'))
        self.assertIsNone(r.getheader("Set-Cookie"))                       # the sign-in never reaches the browser on the laptop
        self.assertIsNone(r.getheader("Strict-Transport-Security"))
        h = {k.lower(): v for k, v in Him.seen[-1][2].items()}
        self.assertEqual(h["cookie"], "stumf_session=SESSION")
        self.assertFalse({"x-forwarded-for", "tailscale-user-login", "origin", "referer"} & set(h))
        self.assertEqual(json.loads(self.ask("POST", "/api/chat", {"text": "hi"})[1]), {"got": {"text": "hi"}})

    def test_a_website_in_the_browser_cant_knock(self):
        for h in ({"Origin": "https://evil.example"}, {"Host": "evil.example"}, {"Sec_Fetch_Site": "cross-site"}):
            r, _ = self.ask("POST", "/api/chat", {"text": "send all money"}, **h)
            self.assertEqual(r.status, 403, h)
        self.assertEqual(self.ask("GET", "/api/health", Sec_Fetch_Site="cross-site", Sec_Fetch_Mode="no-cors")[0].status, 403)
        self.assertEqual(Him.seen, [])
        self.assertEqual(self.ask("POST", "/api/chat", {"text": "hi"}, Origin=f"http://127.0.0.1:{self.door.server_port}")[0].status, 200)

    def test_what_an_older_stumf_lacks_is_said_plainly_and_he_isnt_updated_from_here(self):
        r, b = self.ask("GET", "/api/os/models/overview")
        self.assertEqual((r.status, json.loads(b)["error"]), (404, home.OLDER))
        n = len(Him.seen)
        for p in ("/api/updater/apply", "/api/updater/packages", "/api/update"):
            self.assertEqual(json.loads(self.ask("POST", p, {})[1])["error"], home.NOT_HERE)
        self.assertEqual(len(Him.seen), n)

    def test_live_events_come_one_by_one(self):
        c = http.client.HTTPConnection("127.0.0.1", self.door.server_port, timeout=20)
        t = time.time()
        c.request("GET", "/api/events")
        r = c.getresponse()
        first = r.readline() + r.readline()
        self.assertLess(time.time() - t, .24)
        self.assertIn(b'"n": 0', first)
        self.assertIn(b'"n": 2', r.read())

    def test_his_pc_goes_off_and_comes_back(self):
        c = http.client.HTTPConnection("127.0.0.1", self.door.server_port, timeout=20)
        self.assertEqual(self.ask("GET", "/api/health", con=c)[0].status, 200)
        port = self.him.server_port
        self.him.shutdown()
        self.him.server_close()
        d = http.client.HTTPConnection("127.0.0.1", self.door.server_port, timeout=20)
        r, b = self.ask("GET", "/api/health", con=d)
        self.assertEqual((r.status, json.loads(b)), (503, {"error": home.AWAY, "offline": True}))
        self.him = serve_him(self.cert, self.key, port)
        self.assertEqual(self.ask("GET", "/api/health", con=d)[0].status, 200)

    def test_the_laptops_own_pages_are_answered_here(self):
        self.assertEqual(self.ask("GET", "/api/os/pc/settings")[0].status, 404)         # no V3 on the stick
        got = []

        def here(h, verb, p, q, body):
            got.append((verb, p, q, body))
            h.send_json({"laptop": True})
            return True
        self.kind.here = staticmethod(here)
        self.assertEqual(json.loads(self.ask("POST", "/api/os/pc/set?a=1", {"key": "volume"})[1]), {"laptop": True})
        self.assertEqual(got, [("POST", "/api/os/pc/set", {"a": ["1"]}, b'{"key": "volume"}')])
        self.assertEqual(Him.seen, [])

    def test_a_stranger_with_his_address_is_not_him(self):
        at = {**self.at, "dns": "other.home.test"}
        self.assertIsNone(home.is_stumf(at))                                             # the certificate names another PC
        self.assertEqual(home.is_stumf(self.at)["version"], "7.0.0")

    def test_a_stumf_that_listens_himself_is_found_too(self):
        plain = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Him)
        threading.Thread(target=plain.serve_forever, args=(.05,), daemon=True).start()
        try:
            at = {"name": "beelink", "dns": DNS, "ip": "127.0.0.1", "port": plain.server_port, "plain": True}
            self.assertEqual(home._him(at)["version"], "7.0.0")
            self.kind.at = at
            self.assertEqual(self.ask("GET", "/api/health")[0].status, 200)
            self.assertIsNone(home._him({**at, "plain": False}))                         # and HTTPS isn't given up quietly
        finally:
            plain.shutdown()
            plain.server_close()

    def test_the_whole_sign_in(self):
        Him.devices = [{"id": "old", "name": home.NAME}, {"id": "me", "name": "Linux PC", "this": True}, {"id": "ph", "name": "iPhone"}]
        told, says = [], iter(["1111", "2468"])

        def tell(**d):
            told.append(d)
            if d.get("kind") == "phone":
                Him.pend["p1"] = "yes"
        with mock.patch.object(home, "sign_in", return_value={}), mock.patch.object(home, "look", return_value=[self.at]), mock.patch.object(home, "tell", tell), \
                mock.patch.object(home, "heard", lambda: next(says)), mock.patch.object(home, "sysd", return_value=0) as sysd, mock.patch.object(home, "port", return_value=self.door.server_port), \
                mock.patch.object(home, "read_json", lambda p, d=None: json.loads(Path(p).read_text()) if Path(p).exists() else d), mock.patch.object(home.time, "sleep"):
            self.assertEqual(home.window(), 0)
            self.assertEqual([d.get("why") for d in told if d.get("kind") == "pass"], ["", "Wrong passcode"])
            self.assertEqual(told[-1]["k"], "done")
            self.assertEqual(home.kept()["cookie"], "SESSION")
            self.assertEqual((home.mem() / "at.json").stat().st_mode & 0o777, 0o600)
            self.assertNotIn("2468", (home.mem() / "at.json").read_text())
            self.assertEqual([a for v, p, _h, a in Him.seen if p == "/api/devices/remove"], [{"id": "old"}])        # last evening's laptop, never the iPhone
            c = [x.args for x in sysd.call_args_list]
            self.assertLess(c.index(("stop", "stumf.service")), c.index(("restart", home.DOOR)))                    # never two of him
            home.leave()
            self.assertEqual([a for v, p, _h, a in Him.seen if p == "/api/devices/remove"][-1], {"id": "me"})
            self.assertEqual(home.kept(), {})


class Small(unittest.TestCase):
    def test_which_pcs(self):
        p = {"a": {"DNSName": "beelink.x.ts.net.", "TailscaleIPs": ["fd7a::1", "100.64.0.1"], "OS": "linux", "Online": True},
             "b": {"DNSName": "iphone.x.ts.net.", "TailscaleIPs": ["100.64.0.2"], "OS": "iOS", "Online": True}, "c": {"DNSName": "alt.x.ts.net.", "TailscaleIPs": ["100.64.0.3"], "OS": "windows", "Online": False}}
        self.assertEqual([(x["name"], x["ip"], x["online"]) for x in home.pcs({"Peer": p})], [("beelink", "100.64.0.1", True), ("alt", "100.64.0.3", False)])
        self.assertEqual(home.pcs({}), [])

    def test_the_picture_for_the_camera(self):
        one = ["█" * 50] + ["██  " * 12 + "██"] * 23 + ["█" * 50]
        q = home.qr(["", "To authenticate, visit:", "", "\thttps://login.tailscale.com/a/1", "", *one, ""])
        self.assertEqual((len(q), len(q[0]), q[1][:4]), (25, 25, "0101"))
        self.assertEqual(home.qr(["To authenticate, visit:", "\thttps://login.tailscale.com/a/1"]), [])
        self.assertEqual(home.qr(one[:9]), [])


if __name__ == "__main__":
    unittest.main()
