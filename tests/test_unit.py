"""A job's words reach the asker, whatever he listens with, without a pipe ever crossing the system bus."""
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from stumfos import unit

FAKE = r'''#!/usr/bin/env python3
"""What systemd does with systemd-run's words: it opens the three files itself, after the caller has gone on."""
import os, subprocess, sys
a = sys.argv[1:]; i = a.index("--"); p = dict(x.split("=", 1) for x in a[:i] if x.startswith("Standard"))
if any("refuse" in x for x in a[:i]): sys.exit("Failed to start transient service unit: no")
f = p["StandardInput"]
sys.exit(subprocess.run(a[i + 1:], stdin=open(f[5:], "rb") if f != "null" else subprocess.DEVNULL, stdout=open(p["StandardOutput"][5:], "wb"), stderr=open(p["StandardError"][5:], "wb")).returncode)
'''


class Service(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.t = Path(t.name)
        self.f = self.t / "run"
        self.f.write_text(FAKE)
        self.f.chmod(0o755)
        p = mock.patch.object(unit, "AT", self.t / "at")
        p.start()
        self.addCleanup(p.stop)

    def go(self, cmd, *props, **k):
        r = unit.service(props, ["sh", "-c", cmd], program=str(self.f), **k)
        self.assertEqual(os.listdir(self.t / "at"), [])
        return r

    def files(self, cmd, text=b"", **k):
        with tempfile.TemporaryFile() as i, tempfile.TemporaryFile() as o, tempfile.TemporaryFile() as e:
            i.write(text), i.seek(0)
            r = self.go(cmd, fds=[i.fileno(), o.fileno(), e.fileno()], **k)
            o.seek(0), e.seek(0)
            return r.returncode, o.read(), e.read()

    def test_the_words_come_back(self):
        r = self.go("echo out; echo bad >&2; exit 3")
        self.assertEqual((r.returncode, r.stdout, r.stderr), (3, "out\n", "bad\n"))
        self.assertEqual(self.go("cat", input=b"hello").stdout, "hello")
        self.assertEqual(self.go("cat").stdout, "")

    def test_files_and_a_lot(self):
        self.assertEqual(self.files("cat; echo bad >&2; exit 3", b"hello"), (3, b"hello", b"bad\n"))
        big = os.urandom(3_000_000)
        self.assertEqual(self.files("cat", big), (0, big, b""))

    def test_a_pipe_nobody_closes_and_a_reader_who_left(self):
        r, w = os.pipe()
        r2, w2 = os.pipe()
        os.close(r2)
        t = time.time()
        with open(os.devnull, "wb") as n:
            self.assertEqual(self.go("head -c 400000 /dev/zero; exit 4", fds=[r, w2, n.fileno()]).returncode, 4)
        self.assertLess(time.time() - t, 4)
        for x in (r, w, w2):
            os.close(x)

    def test_too_long_and_refused(self):
        self.assertEqual(self.go("sleep 9", timeout=.4).returncode, 124)
        code, out, err = self.files("echo x", b"")
        self.assertEqual((code, out), (0, b"x\n"))
        r = self.go("echo x", "refuse=1")
        self.assertEqual((r.returncode, r.stdout), (1, ""))
        self.assertIn("Failed to start", r.stderr)


class ComesBack(unittest.TestCase):
    def test_a_restart_comes_back_here_unless_he_chose_fedora(self):
        from stumfos.osupdate import comes_back
        good = {"stumf_good": "f44-20261225-0101"}
        self.assertTrue(comes_back(good, True))
        for env, restarting in ((good, False), ({**good, "stumf_next": "fedora"}, True), ({**good, "stumf_default": "1"}, True), ({}, True), ({"stumf_try": "f44-20261225-0101"}, True)):
            self.assertFalse(comes_back(env, restarting), env)


if __name__ == "__main__":
    unittest.main()
