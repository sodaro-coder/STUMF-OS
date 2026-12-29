"""The way to the owner's STUMF at home (stumfos/home.py): a stand-in for him behind HTTPS on this computer, and the real door in front of it."""
import hashlib
import http.client
import http.server
import io
import json
import os
import ssl
import subprocess
import tarfile
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from stumfos import device, home

DNS = "beelink.home.test"


class Him(http.server.BaseHTTPRequestHandler):
    """What STUMF answers, as far as the door and the sign-in go."""
    protocol_version = "HTTP/1.1"
    seen: list = []
    pend: dict = {}
    code: tuple = ("a" * 40, b"")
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
            if a.get("passcode") != "24681357":
                return self.say({"error": "Wrong passcode"}, 403)
            self.pend["p1"] = "waiting"
            return self.say({"pending": "p1", "code": "123456"})
        if p == "/api/auth/poll":
            return self.say({"status": "approved"}, Set_Cookie="stumf_session=SESSION; HttpOnly; Path=/") if self.pend.get(a.get("id")) == "yes" else self.say({"status": self.pend.get(a.get("id"), "expired")})
        if cookie != "stumf_session=SESSION" and p != "/api/auth/status":
            return self.say({"error": "locked"}, 401)
        if p == "/api/auth/status":
            return self.say({"authed": "SESSION" in cookie})
        if p == "/api/os/code":
            v, b = self.code
            if self.path.endswith("have=" + v):
                return self.say({"same": True, "version": v})
            self.send_response(200)
            for k, x in (("Content-Type", "application/gzip"), ("Content-Length", str(len(b))), ("X-Stumf-Code", v), ("X-Stumf-Sum", hashlib.sha256(b).hexdigest())):
                self.send_header(k, x)
            self.end_headers()
            return self.wfile.write(b)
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


def program(**files):
    o = io.BytesIO()
    with tarfile.open(fileobj=o, mode="w:gz") as t:
        for n, b in {"stumf.py": "1", "native/app.py": "1", **{k.replace("__", "/"): v for k, v in files.items()}}.items():
            i = tarfile.TarInfo(n)
            i.size = len(b)
            t.addfile(i, io.BytesIO(b.encode()))
    return o.getvalue()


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
        cls.own = [mock.patch.object(device, "VAR", d / "var"), mock.patch.object(device, "RUN", d / "run"), mock.patch.object(device, "note")]       # never this computer's own file
        for m in cls.own:
            m.start()
        (d / "var").mkdir()
        (d / "run").mkdir()

    @classmethod
    def tearDownClass(cls):
        cls.env.stop()
        for m in cls.own:
            m.stop()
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
        r, b = self.ask("GET", "/api/os/pc/settings")                                   # no V3 on the stick
        self.assertEqual((r.status, b"isn't on this laptop" in b), (404, True))         # V3 knows a door that has to start again by these words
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
        Him.devices = [{"id": "old", "name": "STUMF OS laptop 1a2b3c4d"}, {"id": "other", "name": "STUMF OS PC 99887766"}, {"id": "first", "name": "STUMF OS laptop"}, {"id": "me", "name": "Linux PC", "this": True}, {"id": "ph", "name": "iPhone"}]
        told, says = [], iter(["1111", "24681357"])

        def tell(**d):
            told.append(d)
            if d.get("kind") == "phone":
                Him.pend["p1"] = "yes"
        with mock.patch.object(home, "sign_in", return_value={}), mock.patch.object(home, "look", return_value=[self.at]), mock.patch.object(home, "tell", tell), \
                mock.patch.object(home, "heard", lambda: next(says)), mock.patch.object(home, "sysd", return_value=0) as sysd, mock.patch.object(home, "port", return_value=self.door.server_port), \
                mock.patch.object(home, "read_json", lambda p, d=None: json.loads(Path(p).read_text()) if Path(p).exists() else d), mock.patch.object(home.time, "sleep"), \
                mock.patch.object(home, "is_live", return_value=True), mock.patch.object(home, "get_online"), mock.patch.object(device, "device_name", return_value="STUMF OS laptop 1a2b3c4d"):
            self.assertEqual(home.window(), 0)
            self.assertEqual([d.get("why") for d in told if d.get("kind") == "pass"], ["", "Wrong passcode"])
            self.assertEqual(told[-1]["k"], "done")
            self.assertEqual(home.kept()["cookie"], "SESSION")
            self.assertEqual((home.mem() / "at.json").stat().st_mode & 0o777, 0o600)
            self.assertNotIn("24681357", (home.mem() / "at.json").read_text())
            self.assertEqual([a for v, p, _h, a in Him.seen if p == "/api/devices/remove"], [{"id": "old"}])        # last evening's self, never the iPhone and never another PC of his
            c = [x.args for x in sysd.call_args_list]
            self.assertLess(c.index(("stop", "stumf.service")), c.index(("restart", home.DOOR)))                    # never two of him
            home.leave()
            self.assertEqual([a for v, p, _h, a in Him.seen if p == "/api/devices/remove"][-1], {"id": "me"})
            self.assertEqual(home.kept(), {})

    def test_two_devices_at_the_same_time(self):
        """Each has a name of its own. His STUMF drops an older helper of the same name when a new one is paired (STUMF V3, core/nodes.py), so with one
        name for all of them the second PC threw the first out. The one that was paired before keeps the name it had."""
        nodes, devs = {}, {}

        def talk(at, path, body=None, cookie="", timeout=0):
            if path == "/api/devices":
                return {"devices": [{"id": i, "name": n, "this": i == cookie} for i, n in devs.items()]}, ""
            if path == "/api/devices/rename":
                devs[body["id"]] = body["name"]
            if path == "/api/devices/remove":
                devs.pop(body["id"])
            if path == "/api/nodes":
                return ({"code": "123"} if body["action"] == "add" else nodes.pop(body["device"], None) and {}), ""
            if path == "/api/node/pair":
                for k in [k for k, n in nodes.items() if n.lower() == body["name"].lower()]:
                    nodes.pop(k)
                nodes[f"n{len(nodes) + 1}-{body['name'][-4:]}"] = body["name"]
                return {"token": "T", "id": next(k for k, n in nodes.items() if n == body["name"])}, ""
            return {}, ""

        class Helper(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"# /api/node/poll")

            def log_message(self, *_a):
                pass
        s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Helper)
        threading.Thread(target=s.serve_forever, args=(.05,), daemon=True).start()
        at = {"name": "beelink", "dns": "x", "ip": "127.0.0.1", "port": s.server_port, "plain": True}
        names = []
        root = Path(self.t.name) / "three"

        def on(who, before=False):
            r = root / who
            for x in ("home", "run", "var"):
                (r / x).mkdir(parents=True, exist_ok=True)
            (r / "install.json").write_text(json.dumps({"whole": True}))
            with mock.patch.dict(os.environ, {"HOME": str(r / "home"), "XDG_RUNTIME_DIR": str(r / "run")}), mock.patch.object(home, "INSTALL", r / "install.json"), mock.patch.object(device, "VAR", r / "var"), \
                    mock.patch.object(home, "is_live", return_value=False), mock.patch.object(home, "sysd", return_value=0), mock.patch.object(home, "talk", talk), mock.patch.object(home, "port", return_value=self.door.server_port), \
                    mock.patch.object(device, "kind", return_value="laptop" if who != "tower" else "PC"), mock.patch.object(device, "note"), mock.patch.object(home, "run"):
                if before:
                    home.keep({"at": at, "cookie": who})
                devs[who] = "Linux PC"
                home.on(at, who)
                self.assertEqual(json.loads((r / "home/.config/stumf-node/node.json").read_text())["id"], home.kept()["node"])
                self.assertEqual(device.mode(), "admin")
                names.append(device.device_name())
                self.assertTrue(home.VISITOR.match(device.host_name()), "a PC that shows him is never taken for the one he lives on")
        try:
            on("old", True)
            on("new")
            on("tower")
            self.assertEqual((len(nodes), len(devs), names[0]), (3, 3, "STUMF OS laptop"))
            self.assertEqual(sorted(devs.values()), sorted(names))
            self.assertRegex(names[1], r"^STUMF OS laptop [0-9a-f]{8}$")
            self.assertRegex(names[2], r"^STUMF OS PC [0-9a-f]{8}$")
            on("new")                                                    # signed in once more: it takes its own old place, nobody else's
            self.assertEqual((len(nodes), len(devs), names[3]), (3, 3, names[1]))
        finally:
            s.shutdown()
            s.server_close()

    def test_on_an_installed_laptop_it_stays_and_brings_his_program(self):
        Him.code = ("a" * 40, program(old="x"))
        root = Path(self.t.name) / "installed"
        inst = root / "install.json"
        w = root / ".config/systemd/user/default.target.wants"
        w.mkdir(parents=True)
        (w / "stumf.service").symlink_to("../stumf.service")
        inst.write_text(json.dumps({"whole": True, "v3": True, "user": "aj"}))
        run = root / "run"
        run.mkdir()
        with mock.patch.dict(os.environ, {"HOME": str(root), "XDG_RUNTIME_DIR": str(run)}), mock.patch.object(home, "INSTALL", inst), mock.patch.object(home, "is_live", return_value=False), \
                mock.patch.object(home, "sysd", return_value=0) as sysd, mock.patch.object(home, "run") as cmd, mock.patch.object(home, "port", return_value=self.door.server_port), mock.patch.object(home.time, "sleep"):
            self.assertTrue(home.may())
            home.on(self.at, "SESSION")
            self.assertEqual({x.name for x in w.iterdir()}, {home.DOOR, home.HELPER})                                  # his real STUMF at every start, and never the laptop's own beside him
            self.assertNotIn(("start", home.END), [x.args for x in sysd.call_args_list])                              # switched off isn't signed out here
            self.assertEqual((home.mem().stat().st_mode & 0o777, (home.mem() / "at.json").stat().st_mode & 0o777), (0o700, 0o600))
            self.assertEqual((run / "stumf-home").resolve(), home.mem().resolve())
            self.assertTrue(home.code())
            app = home.folder() / "STUMF.v2"
            self.assertTrue((app / "native/app.py").is_file() and (app / "old").is_file())
            Him.code = ("b" * 40, program(new="y"))
            self.assertTrue(home.code())                                                                                # he was updated at home
            self.assertEqual(sorted(x.name for x in app.iterdir()), ["native", "new", "stumf.py"])
            Him.code = ("c" * 40, program(**{"..__..__out": "z"}))                                                      # a file that wants out of its folder
            self.assertTrue(home.code())
            self.assertEqual(((home.folder() / "version").read_text().strip(), (root / "out").exists()), ("b" * 40, False))
            home.off()
            self.assertEqual({x.name for x in w.iterdir()}, {"stumf.service"})
            self.assertEqual((home.kept(), (home.folder() / "on").exists()), ({}, False))
            self.assertIn(("tailscale", "logout"), [x.args for x in cmd.call_args_list])

    def test_the_door_starts_again_with_a_new_program(self):
        """It answers this laptop's own pages with his program, which it holds in memory (2026-12-27: Update Center said it wasn't there)."""
        now, slept = ["", ""], []

        def nap(s):
            slept.append(s)
            if s == 1:
                self.kind.count and setattr(home.Door, "asking", max(0, home.Door.asking - 1))
            if len(slept) > 50:
                raise RuntimeError("it never started again")

        def code():
            now[0] = "b" * 40
            return False                        # the look he asked for by hand brought it, not this one
        home.Door.asking = 2                    # someone waits for an answer: that comes first
        with mock.patch.object(home, "version", lambda: now[0]), mock.patch.object(home, "code", code), mock.patch.object(home.time, "sleep", nap), mock.patch.object(home, "sysd") as sysd:
            home.follow()
        self.assertEqual((slept, home.Door.asking), ([90, 1, 1], 0))
        sysd.assert_called_once_with("--no-block", "restart", home.DOOR)

    def test_a_question_counts_until_its_answer_and_the_live_stream_doesnt(self):
        seen = []
        self.kind.here = staticmethod(lambda h, *a: seen.append(home.Door.asking) or h.send_json({}) or True)
        self.ask("GET", "/api/os/pc/settings")
        self.ask("GET", "/api/events")
        with mock.patch.object(home.Door, "answered", lambda h: seen.append(home.Door.asking) or h.send_json({})):
            self.ask("POST", "/api/node/poll", {})                       # the helper waits there for work, all day
        self.assertEqual((seen, home.Door.asking), ([1, 0], 0))

    def test_the_pc_he_lives_on_is_never_turned_into_a_visitor(self):
        f = Path(self.t.name) / "beelink.json"
        f.write_text(json.dumps({"user": "aj", "v3": True, "only": True}))
        told = []
        with mock.patch.object(home, "INSTALL", f), mock.patch.object(home, "is_live", return_value=False), mock.patch.object(home, "tell", lambda **d: told.append(d)), mock.patch.object(home, "sysd") as s:
            self.assertEqual(home.window(), 1)
        self.assertEqual((told[-1]["k"], s.called), ("stop", False))


class Small(unittest.TestCase):
    def test_wifi_names_with_a_colon(self):
        out = "70:WPA2:Home\\:5G\n30:WPA2:Home\\:5G\n55::Cafe\n10:WPA2:\n"
        with mock.patch.object(home, "run", return_value=subprocess.CompletedProcess([], 0, out, "")):
            self.assertEqual(home.networks(), [{"name": "Home:5G", "signal": 70, "locked": True}, {"name": "Cafe", "signal": 55, "locked": False}])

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
