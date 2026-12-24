"""A drive that can't read some of STUMF's files any more: a real btrfs whose data was overwritten underneath it, so reading them fails the way it
does on a worn drive. The locked copy on the stick, and what the installer does with such files. Needs root, loop devices and restic:
    sudo python3 -m unittest tests.disk_copy"""
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import unittest
import uuid
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

from stumfos import carry, common, live, onto, safecopy

U, BU = str(uuid.uuid4()), str(uuid.uuid4())              # each run its own: two drives with one name confuse the kernel


def sh(*c, **k):
    r = subprocess.run([str(x) for x in c], capture_output=True, text=True, **k)
    if r.returncode:
        raise AssertionError(f"{c}: {r.stderr or r.stdout}")
    return r.stdout


@unittest.skipUnless(os.geteuid() == 0 and shutil.which("mkfs.btrfs") and shutil.which("restic") and shutil.which("btrfs-map-logical"), "needs root and restic")
class Copy(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.t = Path(t.name)
        img = self.t / "pc.img"
        sh("truncate", "-s", "1G", img)
        sh("sfdisk", "-q", img, input="label: gpt\nsize=64M,type=L\ntype=L\n")
        self.loop = sh("losetup", "-fP", "--show", img).strip()
        self.addCleanup(lambda: subprocess.run(["losetup", "-d", self.loop]))
        subprocess.run(["partx", "-u", self.loop], capture_output=True)
        for _ in range(50):
            if os.path.exists(self.loop + "p2"):
                break
            time.sleep(.1)
        self.p = self.loop + "p2"
        sh("mkfs.ext4", "-q", "-U", BU, self.loop + "p1"), sh("mkfs.btrfs", "-q", "-f", "-d", "single", "-m", "dup", "-U", U, self.p)
        m = self.t / "m"
        m.mkdir()
        sh("mount", "-o", "max_inline=0", self.p, m)
        sh("btrfs", "subvolume", "create", m / "root"), sh("btrfs", "subvolume", "create", m / "home")
        for d in ("home", "boot", "var", "dev", "proc", "sys", "run", "opt/voice"):
            (m / "root" / d).mkdir(parents=True)
        (m / "root/opt/voice/a.onnx").write_bytes(b"v" * 9000)
        h = m / "home/aj"
        d = h / ".stumf"
        (d / "memory").mkdir(parents=True)
        (d / "models").mkdir()
        (d / "models/big.gguf").write_bytes(os.urandom(5000))
        self.cfg = {"groq_api_key": "gsk_not_a_real_one", "city": "Islip", "voice_file": "/opt/voice/a.onnx", "notes": ["x" * 60] * 200, "plan": "/home/aj/Documents/plan.txt"}
        (d / "config.json").write_text(json.dumps(self.cfg))
        (d / "facts.json").write_text(json.dumps({"facts": [f"fact {n}" for n in range(900)]}))
        (d / "memory/log.jsonl").write_text("".join(json.dumps({"n": n, "t": "said"}) + "\n" for n in range(900)))
        (d / "voice.bin").write_bytes(os.urandom(30000))
        (h / "stumf-backups/20261223/data").mkdir(parents=True)
        (h / "stumf-backups/20261223/data/people.json").write_text(json.dumps({"old": ["y" * 50] * 100}))
        (d / "people.json").write_text(json.dumps({"new": ["y" * 50] * 100}))
        import sqlite3
        c = sqlite3.connect(d / "memory_v3.db")
        c.execute("create table m(t)")
        c.executemany("insert into m values(?)", [("row %d " % n * 20,) for n in range(500)])
        c.commit(), c.close()
        (h / "Documents").mkdir()
        (h / "Documents/plan.txt").write_text("the plan " * 900)
        (h / "Documents/other.txt").write_text("not his " * 900)
        a = h / "stumf/STUMF.v2"
        a.mkdir(parents=True)
        g = lambda *x: sh("git", "-C", a, "-c", "user.name=x", "-c", "user.email=x@x", *x)  # noqa: E731
        g("init", "-q", "-b", "MAIN-BRANCH")
        (a / "stumf.py").write_text("print(1)\n")
        g("add", "-A"), g("commit", "-qm", "from GitHub"), g("update-ref", "refs/remotes/origin/MAIN-BRANCH", "HEAD")
        for n in range(3):
            (a / "own.py").write_text(f"n = {n}\n")
            g("add", "-A"), g("commit", "-qm", f"only here {n}")
        (a / "unsaved.py").write_text("z = 1\n")
        self.head = g("rev-parse", "HEAD").strip()
        sh("chown", "-R", "1000:1000", h)
        os.sync()
        self.where = {r: self._place(h / r) for r in (".stumf/config.json", ".stumf/facts.json", ".stumf/memory/log.jsonl", ".stumf/voice.bin", ".stumf/people.json", ".stumf/memory_v3.db")}
        sh("umount", m)
        self.i = {"drive": self.loop, "model": "Test drive", "size": 1 << 30, "name": "Fedora Linux 43 (Workstation)", "btrfs_uuid": U, "boot_uuid": BU, "grub_dir": "grub2", "root_subvol": "root", "home_subvol": "home",
                  "home_target": "/home", "var_subvol": "root", "var_target": "/", "user": "aj", "uid": 1000, "home_path": "/home/aj"}
        self.stick = self.t / "stick"
        self.stick.mkdir()
        sh("mount", "-t", "tmpfs", "tmpfs", self.stick)
        self.addCleanup(lambda: subprocess.run(["umount", self.stick]))

        @contextmanager
        def stick(write=False):                          # open for writing only while it's written to, as on the real one
            sh("mount", "-o", "remount," + ("rw" if write else "ro"), self.stick)
            try:
                yield self.stick
            finally:
                sh("mount", "-o", "remount,rw", self.stick)
        run = self.t / "run"
        run.mkdir()
        for q in (mock.patch.object(onto, "AT", run / "pc"), mock.patch.object(onto, "FOUND", run / "found"), mock.patch.object(onto, "RUN", run), mock.patch.object(safecopy, "RAW", run / "raw"),
                  mock.patch.object(safecopy, "SAVED", run / "saved"), mock.patch.object(safecopy, "RUN", run), mock.patch.object(live, "stick_files", stick), mock.patch.object(live, "STICK", self.stick), mock.patch.object(live, "unlock", lambda d: None),
                  mock.patch.object(live, "protect_drives", lambda: []), mock.patch.object(common, "HISTORY", self.t / "history")):
            q.start()
            self.addCleanup(q.stop)
        self.said = []

    def _place(self, f):
        """Where on the partition the first bytes of a file lie."""
        ex = [ln for ln in sh("filefrag", "-v", "-b4096", f).splitlines() if re.match(r"\s+0:", ln)][0]
        logical = int(ex.split(":")[2].split("..")[0]) * 4096
        return int(re.search(r"physical (\d+)", sh("btrfs-map-logical", "-l", logical, "-b", 4096, self.p)).group(1))

    def spoil(self, r, how=b"\xff" * 64, at=100):
        """Bytes on the drive that no longer match its checksum. With `how` None only the checksum's own bytes would differ: the text stays whole."""
        with open(self.p, "r+b", buffering=0) as f:
            f.seek(self.where[r] + at)
            f.write(how)
        os.sync()
        subprocess.run(["blockdev", "--flushbufs", self.p])

    def old(self, r):
        with onto.opened(self.i, False) as root:
            return (root / "home/aj" / r).read_bytes()

    def test_the_locked_copy(self):
        r = safecopy.save(self.i, "a few words here", self.said.append, onto.opened)
        self.assertEqual(r["damaged"], [])
        self.assertIn("3 changes that are only on this PC, and 1 file", r["code"])
        repo = self.stick / r["name"]
        have = safecopy.listed(repo, "a few words here", "stumf")
        for f in (".stumf/config.json", ".stumf/memory_v3.db", "stumf/STUMF.v2/unsaved.py", "stumf/STUMF.v2/.git/HEAD", "Documents/plan.txt", "stumf-backups/20261223/data/people.json"):
            self.assertIn(f, have)
        self.assertNotIn(".stumf/models/big.gguf", have)
        self.assertNotIn("Documents/other.txt", have)
        self.assertFalse([p for p in repo.rglob("*") if p.is_file() and b"gsk_not" in p.read_bytes()])
        self.assertNotIn("a few words", "\n".join(self.said))
        with mock.patch("sys.stdin", __import__("io").StringIO("a few words here\n")):
            self.assertEqual(safecopy.main(["open", str(repo), str(self.t / "back")]), 0)
        self.assertEqual(json.loads((self.t / "back/.stumf/config.json").read_text()), self.cfg)
        self.assertEqual(sh("git", "-c", "safe.directory=*", "-C", self.t / "back/stumf/STUMF.v2", "rev-parse", "HEAD").strip(), self.head)
        self.assertEqual((self.t / "back/outside the home folder/opt/voice/a.onnx").read_bytes(), b"v" * 9000)
        with mock.patch("sys.stdin", __import__("io").StringIO("not the right one\n")), self.assertRaisesRegex(common.Stop, "passphrase isn't right"):
            safecopy.main(["open", str(repo), str(self.t / "back2")])

    def test_a_copy_the_stick_spoils_is_found(self):
        real = safecopy.restic

        def bad(repo, phrase, *a, **k):
            if a[0] == "check":
                sh("mount", "-o", "remount,rw", self.stick)
                f = max((repo / "data").rglob("*"), key=lambda p: p.stat().st_size if p.is_file() else 0)
                f.chmod(0o600)
                b = bytearray(f.read_bytes())
                b[len(b) // 2] ^= 1
                f.write_bytes(b)
            return real(repo, phrase, *a, **k)
        with mock.patch.object(safecopy, "restic", bad), self.assertRaisesRegex(common.Stop, "don't count on it"):
            safecopy.save(self.i, "a few words here", self.said.append, onto.opened)
        self.assertTrue(all(p.name.startswith("STUMF copy that is not whole") for p in self.stick.iterdir()))

    def test_closing_the_window_ends_the_copy(self):
        w = onto.Window()
        r, wr = os.pipe()
        old = os.dup(0)
        os.dup2(r, 0), os.close(r)
        try:
            real = safecopy._put

            def put(*a, **k):
                out = real(*a, **k)
                os.close(wr)                                             # Stop was pressed
                time.sleep(5)
                return out
            with mock.patch.object(safecopy, "_put", put), mock.patch.object(w, "ask", lambda *a, **k: "a few words here"), self.assertRaisesRegex(common.Stop, "isn't whole"):
                safecopy.offer(self.i, w)
        finally:
            os.dup2(old, 0), os.close(old)
        self.assertTrue([p for p in self.stick.iterdir()] and all(p.name.startswith("STUMF copy that is not whole") for p in self.stick.iterdir()))

    def test_files_the_drive_cannot_read(self):
        self.spoil(".stumf/facts.json")                                      # letters are gone
        self.spoil(".stumf/memory/log.jsonl", b"9", 6)                       # a wrong number, and it still makes sense
        self.spoil(".stumf/voice.bin")
        self.spoil(".stumf/people.json")
        self.spoil(".stumf/memory_v3.db", b"\xff" * 300, 20)
        with onto.opened(self.i, False) as root, self.assertRaises(OSError) as e:
            (root / "home/aj/.stumf/facts.json").read_bytes()
        self.assertEqual(e.exception.errno, 5)                               # a real read error, not a made-up one
        r = safecopy.save(self.i, "a few words here", self.said.append, onto.opened)
        got = {x["path"]: x["got"] for x in r["damaged"]}
        self.assertEqual(set(got), {".stumf/facts.json", ".stumf/memory/log.jsonl", ".stumf/voice.bin", ".stumf/people.json", ".stumf/memory_v3.db"})
        self.assertEqual(got[".stumf/memory/log.jsonl"], "whole")
        self.assertIn("can't be told", got[".stumf/voice.bin"])
        have = safecopy.listed(self.stick / r["name"], "a few words here", "damaged")
        self.assertEqual(have[".stumf/voice.bin"], 30000)
        # the installer: it names each one, says what it found, and stops when he says nothing
        asked = []
        with self.assertRaisesRegex(common.Stop, "nothing was installed or changed"):
            onto.comes_along(self.i, lambda q, kind="", **m: asked.append((kind, m)) or "", self.said.append)
        L = {x["name"]: x for x in asked[0][1]["list"]}
        self.assertEqual(asked[0][1]["can"], 2)
        self.assertIn("read past the drive's own check", L[".stumf/memory/log.jsonl"]["is"])
        self.assertIn("a whole copy from", L[".stumf/people.json"]["is"])
        self.assertEqual(L[".stumf/facts.json"]["is"], "")
        self.assertTrue(all("the drive can't read it" == x["why"] for x in L.values()), L)
        # MEND puts the two whole ones in place, the others are said again, GO goes on and remembers them
        answers = iter(["MEND", "GO"])
        rec = onto.comes_along(self.i, lambda q, kind="", **m: next(answers), self.said.append)
        self.assertEqual(sorted(rec["accepted"]), [".stumf/facts.json", ".stumf/memory_v3.db", ".stumf/voice.bin"])
        self.assertIn("old", json.loads(self.old(".stumf/people.json")))
        self.assertEqual(len(self.old(".stumf/memory/log.jsonl").splitlines()), 900)
        with onto.opened(self.i, False) as root:
            h = root / "home/aj/.stumf"
            self.assertTrue((h / "people.json.damaged").exists() and (h / "memory/log.jsonl.damaged").exists())
            self.assertEqual((h / "people.json").stat().st_uid, 1000)
            rec["code"]["dir"] = str(root / "home/aj/stumf/STUMF.v2")        # (a running PC has it at its own place)
            now = carry.compare(rec, root / "home/aj")
        self.assertTrue(now["ok"], now["differ"])

    def test_old_damage_does_not_count_against_a_new_system(self):
        self.spoil(".stumf/facts.json")
        m = self.t / "m"
        sh("mount", self.p, m)
        try:
            (m / "new/usr").mkdir(parents=True)
            (m / "new/usr/a").write_bytes(os.urandom(50000))
            with self.assertRaises(OSError):
                (m / "home/aj/.stumf/facts.json").read_bytes()
            self.assertNotRegex(sh("btrfs", "device", "stats", m), r"corruption_errs\s+0\b")       # the drive's own count went up
            self.assertEqual(common.cannot_read(m / "new"), [])
            self.assertEqual(common.cannot_read(m / "home"), ["aj/.stumf/facts.json"])
        finally:
            sh("umount", m)

    def test_his_settings_with_every_key(self):
        self.spoil(".stumf/config.json", b"g", 2)                            # the text lies there whole: one letter was written with the same value, its check wasn't
        answers = iter(["MEND"])
        with open(self.p, "rb") as f:
            f.seek(self.where[".stumf/config.json"])
            self.assertIn(b"groq_api_key", f.read(64))
        rec = onto.comes_along(self.i, lambda q, kind="", **m: next(answers), self.said.append)      # still readable: nothing is asked
        self.assertIn("groq_api_key", rec["keys"])

    def test_damaged_history_of_his_code(self):
        with onto.opened(self.i, False) as root:
            a = root / "home/aj/stumf/STUMF.v2"
            blob = sh("git", "-c", "safe.directory=*", "-C", a, "rev-parse", "HEAD:own.py").strip()
            at = self._place(a / ".git/objects" / blob[:2] / blob[2:])
        with open(self.p, "r+b", buffering=0) as f:
            f.seek(at + 4)
            f.write(b"\xff\xff")
        subprocess.run(["blockdev", "--flushbufs", self.p])
        r = safecopy.save(self.i, "a few words here", self.said.append, onto.opened)
        self.assertIn("Part of their history can't be read", r["code"])
        self.assertTrue(any(blob[2:] in x["path"] for x in r["damaged"]))


if __name__ == "__main__":
    unittest.main()
