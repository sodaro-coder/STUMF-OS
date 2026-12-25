"""Several parts of STUMF OS use the drive at the same moment: the start check, an update, the desktop's status and a button."""
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from stumfos import boot  # noqa: E402

INFO = {"btrfs_uuid": "11111111-aaaa", "boot_uuid": "22222222-bbbb", "grub_dir": "grub2"}
WRITER = """
import sys; sys.path.insert(0, sys.argv[1])
from pathlib import Path
from stumfos import boot
d = boot.Disk(Path(sys.argv[2]), Path(sys.argv[2]) / "grub2", "x")
for i in range(40):
    d.mark(f"{sys.argv[3]}-{i}", state="good")
"""


class Together(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.dir, self.on, self.log = Path(self.t.name), set(), []
        self.addCleanup(self.t.cleanup)

        def run(*c, **_k):
            c = [str(x) for x in c]
            self.log.append(c)
            if c[0] == "mount":
                self.on.add(c[-1])
                (Path(c[-1]) / "grub2").mkdir(exist_ok=True)
            if c[0] == "umount":
                self.on.discard(c[1])
                (Path(c[1]) / "grub2").rmdir()
            return subprocess.CompletedProcess(c, 0, "", "")
        for k, v in {"RUN": self.dir, "run": run, "read_json": lambda *_a: INFO}.items():
            p = mock.patch.object(boot, k, v)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(boot.os.path, "ismount", lambda w: str(w) in self.on)
        p.start()
        self.addCleanup(p.stop)

    def test_the_one_who_finishes_first_leaves_the_drive_to_the_others(self):
        first, go = threading.Event(), threading.Event()

        def short():
            with boot.disk():
                first.set()
                go.wait(5)
        t = threading.Thread(target=short)
        t.start()
        first.wait(5)
        with boot.disk() as d:
            go.set()
            t.join(5)
            self.assertIn(str(d.top), self.on)
            self.assertTrue(d.grub.is_dir())
        self.assertEqual((self.on, boot.OPEN), (set(), {}))
        self.assertEqual([p.name for p in self.dir.iterdir()], [])

    def test_two_programs_never_share_a_mount(self):
        with boot.disk() as a, mock.patch.object(boot.os, "getpid", lambda: 4_000_000):
            with boot.disk() as b:
                self.assertNotEqual((a.top, a.grub), (b.top, b.grub))
            self.assertIn(str(a.top), self.on)
        self.assertEqual(self.on, set())

    def test_a_failure_inside_still_lets_go(self):
        with self.assertRaises(ZeroDivisionError), boot.disk():
            1 / 0
        self.assertEqual((self.on, boot.OPEN), (set(), {}))


class Notes(unittest.TestCase):
    def test_no_note_about_a_system_gets_lost(self):
        with tempfile.TemporaryDirectory() as t:
            (Path(t) / "stumfos").mkdir()
            env = {**os.environ, "STUMFOS_RUN": t + "/run"}
            ps = [subprocess.Popen([sys.executable, "-c", WRITER, str(ROOT), t, w], env=env) for w in "abc"]
            self.assertEqual([p.wait(60) for p in ps], [0, 0, 0])
            self.assertEqual(len(json.loads((Path(t) / "stumfos/state.json").read_text())["systems"]), 120)


if __name__ == "__main__":
    unittest.main()
