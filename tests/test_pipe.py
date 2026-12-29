"""The real stumf-pipe (pipe/), two of them on this computer that find each other through a folder instead of the public lookup. STUMF_PIPE says where it is; without it there is nothing to try.
The way over the internet is tried by lab/lend_net.py on GitHub (.github/workflows/pipe.yml)."""
import http.client
import http.server
import os
import shutil
import signal
import socket
import subprocess
import tempfile
import threading
import time
import unittest
import unittest.mock
from pathlib import Path

B = os.environ.get("STUMF_PIPE", "")


class Back(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    asked = 0

    def do_POST(self):
        Back.asked += 1
        b = self.rfile.read(int(self.headers["Content-Length"]))[::-1]
        self.send_response(200)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def log_message(self, *_a):
        pass


@unittest.skipUnless(B, "STUMF_PIPE isn't set")
class Pipe(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.d, True)
        (self.d / "look").mkdir()
        self.s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Back)
        threading.Thread(target=self.s.serve_forever, daemon=True).start()
        self.addCleanup(self.s.server_close)
        self.addCleanup(self.s.shutdown)
        self.id = {}
        for k in "abc":
            (self.d / k).write_bytes(os.urandom(32))
            (self.d / k).chmod(0o600)
            self.id[k] = self.run_("id", "--key", self.d / k).stdout.strip()

    def run_(self, *a):
        return subprocess.run([B, *map(str, a)], capture_output=True, text=True, timeout=20)

    def start(self, name, *a):
        f = open(self.d / f"{name}.said", "a")
        p = subprocess.Popen([B, *map(str, a)], stdin=subprocess.PIPE, stderr=f, env={**os.environ, "STUMF_PIPE_TEST_FOLDER": str(self.d / "look")})
        f.close()
        self.addCleanup(lambda: (p.kill(), p.wait(), p.stdin.close()))
        return p

    def said(self, name):
        return (self.d / f"{name}.said").read_text().splitlines()

    def listen(self, *more):
        p = self.start("listen", "listen", "--key", self.d / "a", "--to", f"127.0.0.1:{self.s.server_port}", *more)
        time.sleep(.7)
        return p

    def dial(self, key="b"):
        p = self.start(key, "dial", "--key", self.d / key, "--id", self.id["a"], "--at", "127.0.0.1:0")
        for _ in range(100):
            if self.said(key):
                break
            time.sleep(.05)
        return p, int(self.said(key)[0].rpartition(":")[2])

    def ask(self, port, b=b"hello", timeout=40):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
        try:
            c.request("POST", "/", b)
            return c.getresponse().read() == b[::-1]
        except (OSError, http.client.HTTPException):
            return False
        finally:
            c.close()

    def test_many_at_once_and_big(self):
        self.listen("--allow", self.id["b"])
        p, port = self.dial()
        self.assertTrue(all(self.ask(port) for _ in range(30)))
        R = []
        T = [threading.Thread(target=lambda: R.append(self.ask(port, os.urandom(300_000)))) for _ in range(12)]
        [t.start() for t in T]
        [t.join() for t in T]
        self.assertEqual(R, [True] * 12)
        self.assertTrue(self.ask(port, os.urandom(20_000_000)))
        time.sleep(2.5)
        self.assertEqual(self.said("b")[1:], ["connected directly"])

    def test_only_the_allowed_key(self):
        self.listen("--allow", self.id["b"])
        _, port = self.dial("c")
        n = Back.asked
        self.assertFalse(self.ask(port))
        self.assertEqual(Back.asked, n)                                      # not a byte got through
        self.assertIn("turned away: another PC than the one that was let in", self.said("listen"))
        self.assertIn("turned away: the other PC lets in somebody else", self.said("c"))

    def test_without_allow_anybody_with_the_id(self):
        self.listen()
        n = int.from_bytes(bytes.fromhex(self.id["a"]), "big") << 4
        self.id["a"] = "".join("ybndrfg8ejkmcpqxot1uwisza345h769"[n >> (5 * k) & 31] for k in range(51, -1, -1))        # z-base-32, the other way to write an id
        for k in "bc":
            _, port = self.dial(k)
            self.assertTrue(self.ask(port))

    def test_it_finds_the_other_again(self):
        a = self.listen("--allow", self.id["b"])
        _, port = self.dial()
        self.assertTrue(self.ask(port))
        a.send_signal(signal.SIGTERM)
        self.assertEqual(a.wait(5), 0)                                       # a clean end is told, so the next try is at once
        self.assertEqual(self.said("listen")[-1], "stopped")
        a = self.listen("--allow", self.id["b"])
        self.assertTrue(self.ask(port))
        a.kill()                                                             # like a PC that lost its power or fell asleep
        a.wait()
        self.listen("--allow", self.id["b"])
        end = time.time() + 40
        while not self.ask(port) and time.time() < end:
            time.sleep(.3)
        self.assertLess(time.time(), end)

    def many(self, key="b", *more):
        """One dial for every PC: a connection says first which one it wants."""
        p = self.start(key, "dial", *more, "--key", self.d / key, "--at", "127.0.0.1:0")
        for _ in range(100):
            if self.said(key):
                break
            time.sleep(.05)
        return p, int(self.said(key)[0].rpartition(":")[2])

    def ask_one(self, port, id, b=b"hello"):
        try:
            with socket.create_connection(("127.0.0.1", port), 60) as s:
                s.sendall(id.encode() + b"\n" + f"POST / HTTP/1.1\r\nHost: x\r\nConnection: close\r\nContent-Length: {len(b)}\r\n\r\n".encode() + b)
                t = b""
                while x := s.recv(65536):
                    t += x
            return t.endswith(b[::-1]) and bool(t)
        except OSError:
            return False

    def test_one_dial_for_many(self):
        self.listen("--allow", self.id["b"])
        self.start("listen2", "listen", "--key", self.d / "c", "--to", f"127.0.0.1:{self.s.server_port}", "--allow", self.id["b"])
        _, port = self.many()
        R = []
        away = "ab" * 32                                                     # one that isn't there holds up nobody
        T = [threading.Thread(target=lambda i=i, n=n: R.append((i == away) != self.ask_one(port, i, os.urandom(1000 * n + 1)))) for n in range(8) for i in (self.id["a"], self.id["c"], away)]
        t = time.time()
        [x.start() for x in T]
        [x.join() for x in T if x is not T[2]]
        self.assertEqual((all(R), len(R) >= 23, time.time() - t < 40), (True, True, True))
        for bad in (b"", b"x" * 65, b"GET / HTTP/1.1\r\nHost: x\r\n\r\n" + b" " * 60, self.id["a"].encode() + b" "):
            with socket.create_connection(("127.0.0.1", port), 10) as s:
                s.sendall(bad)
                s.shutdown(socket.SHUT_WR)
                try:
                    self.assertEqual(s.recv(10), b"")
                except ConnectionResetError:                                 # nothing came either way
                    pass
        self.assertTrue(self.ask_one(port, self.id["a"]))
        time.sleep(2.5)
        self.assertIn(self.id["c"] + ": connected directly", self.said("b"))

    @unittest.skipUnless(os.environ.get("STUMF_RELAY"), "STUMF_RELAY (iroh-relay with its server) isn't set")
    def test_through_a_relay_alone(self):
        """With a relay on this computer: --relay-only uses no address of either side, two PCs may sit at one desk, and when one goes the other one is found."""
        r = subprocess.Popen([os.environ["STUMF_RELAY"], "--dev"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(lambda: (r.kill(), r.wait()))
        time.sleep(1.5)
        with unittest.mock.patch.dict(os.environ, {"STUMF_PIPE_TEST_RELAY": "http://127.0.0.1:3340"}):
            L = []
            for n in ("one", "two"):
                L.append(self.start(n, "listen", "--relay-only", "--key", self.d / "a", "--to", f"127.0.0.1:{self.s.server_port}"))
                time.sleep(1.5)
            self.assertNotRegex((self.d / "look" / self.id["a"]).read_text(), r"(?m)^\d+\.\d+\.\d+\.\d+:")
            _, port = self.many("b", "--relay-only")
            self.assertTrue(self.ask_one(port, self.id["a"], os.urandom(200_000)))
            time.sleep(2.5)
            self.assertIn(self.id["a"] + ": connected through a relay", self.said("b"))
            self.assertFalse([x for x in self.said("b") if "directly" in x])
            for p in L:                                                      # whichever of the two it was
                p.send_signal(signal.SIGTERM)
                p.wait(8)
                if p is L[0]:
                    end = time.time() + 40
                    while not self.ask_one(port, self.id["a"]) and time.time() < end:
                        time.sleep(.3)
                    self.assertLess(time.time(), end)

    def test_it_ends_with_its_starter(self):
        p, _ = self.dial()
        p.stdin.close()
        self.assertEqual(p.wait(5), 0)

    def test_only_this_pc_and_only_a_key_of_ones_own(self):
        for a in (("listen", "--key", self.d / "a", "--to", "192.168.1.1:80"), ("listen", "--key", self.d / "a", "--to", "127.0.0.2:80"), ("listen", "--key", self.d / "a", "--to", "127.0.0.1:0"),
                  ("dial", "--key", self.d / "a", "--id", self.id["b"], "--at", "0.0.0.0:4000"), ("dial", "--key", self.d / "a", "--id", "zz", "--at", "127.0.0.1:0"), ("dial", "--relay-only", "--key", self.d / "a"), ("listen", "--key", self.d / "a"), ("id",), ("id", "--key", self.d / "none"), ()):
            r = self.run_(*a)
            self.assertEqual((r.returncode, r.stdout, r.stderr.count("\n")), (2, "", 1), a)
        (self.d / "a").chmod(0o644)
        self.assertIn("600", self.run_("id", "--key", self.d / "a").stderr)
        (self.d / "b").write_bytes(b"short")
        self.assertIn("32 bytes", self.run_("id", "--key", self.d / "b").stderr)
        self.assertEqual({len(x) for x in self.id.values()}, {64})

    def test_a_silent_port_doesnt_hang_forever(self):
        self.s.shutdown()
        self.s.server_close()
        self.listen("--allow", self.id["b"])
        _, port = self.dial()
        t = time.time()
        self.assertFalse(self.ask(port))
        self.assertLess(time.time() - t, 8)
        s = socket.create_connection(("127.0.0.1", port))
        s.close()


if __name__ == "__main__":
    unittest.main()
