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


class NotItsFault(unittest.TestCase):
    """2026-12-25: a check that was already failing on the version in use took every new version back."""
    BAD = {"name": "STUMF's data", "ok": False, "important": True, "why": "STUMF's facts.db doesn't open (database disk image is malformed)."}

    def look(self, *bad):
        return {"ok": not bad, "checks": [{"name": "drive", "ok": True, "important": True, "why": ""}, *bad]}

    def test_what_was_already_so_is_let_through_and_still_shown(self):
        from stumfos.health import not_its_fault
        r = not_its_fault(self.look(self.BAD), {"running": "a", "checks": [dict(self.BAD)]}, "a")
        self.assertTrue(r["ok"])
        self.assertIn("malformed", str(r["checks"]))

    def test_anything_new_still_takes_it_back(self):
        from stumfos.health import not_its_fault
        login = {"name": "login screen", "ok": False, "important": True, "why": "The login screen isn't running."}
        for before in ({}, {"running": "b", "checks": [self.BAD]}, {"running": "a", "checks": [{**self.BAD, "ok": True, "why": ""}]}, {"running": "a", "checks": [{**self.BAD, "why": "another"}]}):
            self.assertFalse(not_its_fault(self.look(self.BAD), before, "a")["ok"], before)
        self.assertFalse(not_its_fault(self.look(self.BAD, login), {"running": "a", "checks": [self.BAD]}, "a")["ok"])


class UnderHisHands(unittest.TestCase):
    def ask(self, **x):
        from types import SimpleNamespace as N
        from unittest import mock
        from stumfos import health
        x = {"User": "1000", "Class": "user", "Seat": "seat0", "State": "active", **x}
        say = lambda *a: N(stdout="  4 1000 tester seat0 tty1\n" if "list-sessions" in a else "".join(f"{k}={v}\n" for k, v in x.items()))  # noqa: E731
        with mock.patch.object(health, "run", say), mock.patch.object(health, "owner", lambda: N(pw_uid=1000)):
            return health.somebody_works_here()

    def test_a_failed_trial_does_not_restart_the_pc_while_he_works(self):
        self.assertTrue(self.ask())

    def test_the_login_screen_or_a_closing_session_is_nobody(self):
        for x in ({"User": "970"}, {"Class": "greeter"}, {"Class": "manager", "Seat": ""}, {"State": "closing"}):
            self.assertFalse(self.ask(**x), x)


class SlowStart(unittest.TestCase):
    def ask(self, answers_at, runs):
        from unittest import mock
        from stumfos import health
        now = [0.0]
        clock = mock.Mock(time=lambda: now[0], sleep=lambda s: now.__setitem__(0, now[0] + s))
        with mock.patch.object(health, "time", clock), mock.patch.object(health, "read_json", lambda *a: {"v3": True}), \
                mock.patch.object(health, "stumf_says", lambda: {} if now[0] >= answers_at else None), mock.patch.object(health, "stumf_runs", lambda: runs(now[0])):
            return health._stumf(), now[0]

    def test_a_slow_drive_gets_more_time_and_a_crash_does_not(self):
        self.assertEqual(self.ask(600, lambda t: "77")[0], "")
        why, t = self.ask(9999, lambda t: "77")
        self.assertIn("15 minutes", why)
        why, t = self.ask(9999, lambda t: str(int(t // 60)))
        self.assertIn("7 minutes", why)
        self.assertLess(t, 440)
        self.assertLess(self.ask(9999, lambda t: "")[1], 440)


class NotEveryNight(unittest.TestCase):
    """A layer this PC went back from isn't built again by itself, only the next one, or when he presses the button."""
    def test_it_is_remembered_and_skipped(self):
        import contextlib
        import json
        import tempfile
        from pathlib import Path
        from unittest import mock
        from stumfos import boot, manager
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "usr/lib/stumf-os/deployment.json"
            f.parent.mkdir(parents=True)
            f.write_text(json.dumps({"commit": "abc"}))
            S = {"systems": {}}
            d = mock.Mock(path=lambda v: Path(t), state=lambda: S, mark=lambda v, **k: S["systems"].setdefault(v, {}).update(k))
            boot.Disk.give_up(d, "f44-20261226-0222", "STUMF didn't answer.")

            @contextlib.contextmanager
            def disk():
                yield d
            with mock.patch.object(manager.boot, "disk", disk):
                self.assertIn("STUMF didn't answer.", manager.went_back("abc"))
                self.assertEqual((manager.went_back("next one"), manager.went_back("")), ("", ""))


class ComesBack(unittest.TestCase):
    def test_a_restart_comes_back_here_unless_he_chose_fedora(self):
        from stumfos.osupdate import comes_back
        good = {"stumf_good": "f44-20261225-0101"}
        self.assertTrue(comes_back(good, True))
        for env, restarting in ((good, False), ({**good, "stumf_next": "fedora"}, True), ({**good, "stumf_default": "1"}, True), ({}, True), ({"stumf_try": "f44-20261225-0101"}, True)):
            self.assertFalse(comes_back(env, restarting), env)


if __name__ == "__main__":
    unittest.main()
