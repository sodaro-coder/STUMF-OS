"""What STUMF uses is found wherever his records name it, and only what nothing names can be removed."""
import random
import re
import time
import gzip
import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from stumfos import keep


def home(t: Path) -> Path:
    """A home folder like the owner's: papers in five places, some of them STUMF's."""
    h = t / "mnt/home/aj"
    w = lambda p, x="x": ((h / p).parent.mkdir(parents=True, exist_ok=True), (h / p).write_text(x))  # noqa: E731
    for p in ("Documents/lease signed.pdf", "Documents/old taxes.pdf", "Documents/Letters/offer 12.docx", "Documents/Letters/party.docx", "Downloads/sellers list.csv", "Downloads/game.iso", "Downloads/Invoice 0042.pdf",
              "Desktop/logo final.png", "Desktop/funny.png", "Pictures/2025/beach.jpg", "Videos/clip.mp4", "Projects/roof site/index.html", "Projects/roof site/a.css", "Projects/other/readme.md", "Music/song.mp3", "Work/été.txt",
              "Notes/idea.md", "Scans/linked.pdf", ".ssh/id_ed25519", ".config/google-chrome/Default/Cookies", ".local/share/keyrings/login.keyring", ".cache/thumb/1", ".cache/huggingface/m.bin", ".local/share/Trash/files/a",
              ".var/app/org.mozilla.firefox/x", ".var/app/org.game/y", "stumf/STUMF.v2/stumf.py", "stumf-backups/1/config.json", "STUMF-backup.zip"):
        w(p)
    w(".stumf/config.json", json.dumps({"groq_api_key": "enc:v1:abc", "lease_file": "/home/aj/Documents/lease signed.pdf", "watch": "~/Projects/roof site", "photo": "file:///home/aj/Desktop/logo%20final.png", "empty_key": ""}))
    w(".stumf/os/tasks.json", '{"text": "Send \\/home\\/aj\\/Documents\\/Letters\\/offer 12.docx to them, then rest", "n": "/home/aj/Work/\\u00e9t\\u00e9.txt"}')
    c = sqlite3.connect(h / ".stumf/memory.db")
    c.execute("create table facts (id integer, text text)")
    c.executemany("insert into facts values (?,?)", [(1, "Aj keeps the numbers in ~/Downloads/sellers list.csv."), (2, "He sent Invoice 0042.pdf to the roofer"), (3, "nothing")] + [(i, "x" * 900) for i in range(4, 40)])
    c.commit()
    c.close()
    (h / ".stumf/logs").mkdir()
    (h / ".stumf/logs/a.log").write_text("saved to /home/aj/Downloads\nopened /home/aj/Notes/idea.md ok\n")
    with gzip.open(h / ".stumf/logs/b.log.gz", "wb") as f:
        f.write(b"nothing here")
    os.symlink("../Scans/linked.pdf", h / ".stumf/scan.pdf")
    os.symlink("/opt/stumf-voice/voice.onnx", h / ".stumf/voice.onnx")
    r = t / "mnt/root"
    (r / "opt/stumf-voice").mkdir(parents=True)
    (r / "opt/stumf-voice/voice.onnx").write_text("v")
    (r / "etc/systemd/system").mkdir(parents=True)
    (r / "etc/systemd/system/stumf-tunnel.service").write_text("[Service]\nExecStart=/opt/stumf-voice/run --home /home/aj/Notes\n")
    return h


class Find(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.t = tempfile.TemporaryDirectory()
        cls.h = home(Path(cls.t.name))
        cls.k = keep.Keep(cls.h, "/home/aj", Path(cls.t.name) / "mnt/root")
        cls.d = cls.k.look()
        cls.used = {x["path"] for x in cls.d["used"]}
        cls.remove = {x["path"] for x in cls.d["remove"]}

    @classmethod
    def tearDownClass(cls):
        cls.t.cleanup()

    def test_every_place_his_records_name(self):
        self.assertEqual(self.used, {"Documents/lease signed.pdf", "Documents/Letters/offer 12.docx", "Work/été.txt", "Downloads/sellers list.csv", "Desktop/logo final.png", "Projects/roof site", "Scans/linked.pdf", "Notes/idea.md", "Notes"})

    def test_only_by_name_is_unsure_and_kept(self):
        self.assertEqual([x["path"] for x in self.d["unsure"]], ["Downloads/Invoice 0042.pdf"])

    def test_what_can_go(self):
        self.assertEqual(self.remove, {"Documents/old taxes.pdf", "Documents/Letters/party.docx", "Downloads/game.iso", "Desktop/funny.png", "Pictures", "Videos", "Projects/other", "Music", ".cache/thumb", ".local/share/Trash", ".var/app/org.game"})

    def test_nothing_kept_is_under_anything_removed(self):
        for r in [x["path"] for k in ("used", "unsure") for x in self.d[k]] + [".stumf", "stumf", ".ssh", ".config/google-chrome", ".local/share/keyrings", ".cache/huggingface", ".var/app/org.mozilla.firefox", "STUMF-backup.zip", "stumf-backups"]:
            self.assertFalse(keep.Keep._under(r, self.remove), r)
            self.assertFalse([x for x in self.remove if x.startswith(r + "/")], r)

    def test_places_outside_the_home_folder(self):
        self.assertIn("/opt/stumf-voice/voice.onnx", {x["path"] for x in self.d["outside"]})

    def test_what_he_adds_himself(self):
        d = keep.Keep(self.h, "/home/aj", extra=["~/Pictures/2025", "/home/aj/Music/song.mp3"]).look()
        r = {x["path"] for x in d["remove"]}
        self.assertNotIn("Music", r)
        self.assertNotIn("Pictures", r)
        self.assertIn("Videos", r)

    def test_nothing_from_inside_a_file_is_told(self):
        self.assertNotIn("enc:v1", json.dumps(self.d))


class Whole(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.h = home(Path(t.name))

    def test_damage_is_seen_and_the_newest_whole_copy_is_found(self):
        f = self.h / ".stumf/config.json"
        self.assertEqual(keep.opens(f), "")
        (self.h / "stumf-backups/1/config.json").write_text('{"groq_api_key": "old"}')
        (self.h / "stumf-backups/2").mkdir()
        (self.h / "stumf-backups/2/config.json").write_text("{broken")
        f.write_text('{"groq_api_key": ')
        self.assertTrue(keep.opens(f))
        self.assertEqual(keep.good_copy(self.h, ".stumf/config.json"), self.h / "stumf-backups/1/config.json")
        d = self.h / ".stumf/memory.db"
        self.assertEqual(keep.opens(d), "")
        b = bytearray(d.read_bytes())
        b[4096:9000] = os.urandom(9000 - 4096)
        d.write_bytes(b)
        self.assertTrue(keep.opens(d))
        self.assertIsNone(keep.good_copy(self.h, ".stumf/memory.db"))

    def test_counts_hold_names_never_values(self):
        c = keep.counts(self.h)
        self.assertEqual(c["keys"], ["groq_api_key"])
        self.assertEqual(c["databases"], {".stumf/memory.db": 39})
        self.assertNotIn("enc:v1", json.dumps(c))


class Away(unittest.TestCase):
    def test_what_he_uses_elsewhere_comes_along(self):
        with tempfile.TemporaryDirectory() as t:
            old, new, home = Path(t, "old"), Path(t, "new"), Path(t, "home/aj")
            for f, x in (("opt/stumf-voice/voice.onnx", "v"), ("opt/tool/bin/run", "r"), ("opt/google/chrome/chrome", "big"), ("usr/local/bin/helper", "h"), ("srv/list.csv", "1"), ("etc/passwd", "p")):
                (old / f).parent.mkdir(parents=True, exist_ok=True)
                (old / f).write_text(x)
            (new / "usr/local/bin").mkdir(parents=True)
            (home / ".stumf").mkdir(parents=True)
            (home / ".stumf/config.json").write_text(json.dumps({"tool": "/opt/tool", "browser": "/opt/google/chrome/chrome", "path": "/usr/local/bin:/usr/bin", "h": "/usr/local/bin/helper", "l": "/srv/list.csv", "p": "/etc/passwd"}))
            os.symlink("/opt/stumf-voice/voice.onnx", home / ".stumf/voice.onnx")
            L = keep.Keep(home, "/home/aj", old).away()
            self.assertEqual(keep.bring_away(L, old, home, "/home/aj", new, os.getuid()), [])
            got = lambda p: os.readlink(new / p) if os.path.islink(new / p) else None  # noqa: E731
            for p in ("opt/stumf-voice/voice.onnx", "opt/tool", "usr/local/bin/helper", "srv/list.csv"):
                self.assertEqual(got(p), f"/home/aj/stumf-from-fedora/{p}")
                self.assertTrue((home / "stumf-from-fedora" / p).exists())
            self.assertEqual(sorted(os.listdir(new / "opt")), ["stumf-voice", "tool"])
            self.assertFalse(os.path.islink(new / "usr/local/bin"))
            (home / "stumf-from-fedora/srv/list.csv").write_text("newer")               # a second time changes nothing he has by now
            keep.bring_away(L, old, home, "/home/aj", new, os.getuid())
            self.assertEqual((home / "stumf-from-fedora/srv/list.csv").read_text(), "newer")

    def test_a_copy_that_was_cut_off_is_never_taken_for_a_whole_one(self):
        with tempfile.TemporaryDirectory() as t:
            old, new, home = Path(t, "old"), Path(t, "new"), Path(t, "home/aj")
            for f in ("a", "b"):
                (old / "opt/tool").mkdir(parents=True, exist_ok=True)
                (old / "opt/tool" / f).write_text(f)
            new.mkdir()
            home.mkdir(parents=True)
            L = [{"path": "/opt/tool", "size": 2}]
            with mock.patch.object(keep, "run", side_effect=lambda *a, **k: (Path(a[-1]).mkdir(parents=True), Path(a[-1], "a").write_text("a"), mock.Mock(returncode=124))[2] if a[0] == "cp" else mock.Mock(returncode=0)):
                self.assertEqual(keep.bring_away(L, old, home, "/home/aj", new, os.getuid()), ["/opt/tool"])
            self.assertFalse((home / "stumf-from-fedora/opt/tool").exists())
            self.assertEqual(keep.bring_away(L, old, home, "/home/aj", new, os.getuid()), [])
            self.assertEqual(sorted(os.listdir(home / "stumf-from-fedora/opt")), ["tool"])
            self.assertEqual(sorted(os.listdir(home / "stumf-from-fedora/opt/tool")), ["a", "b"])

    def test_a_lot_of_records_is_read_quickly_and_says_how_far_it_is(self):
        with tempfile.TemporaryDirectory() as t:
            h = Path(t, "home/aj")
            (h / ".stumf").mkdir(parents=True)
            (h / "stumf").mkdir()
            (h / "stumf-backups").mkdir()
            words = " and then the mail to the roofer was saved as a draft for later" * 4
            for d in (h / ".stumf/a.jsonl", h / ".stumf/b.jsonl"):
                d.write_text("".join(f'{{"text": "opened ~/stumf/STUMF.v2/core/x{i}.py{words}"}}\n' for i in range(6000)))
            (h / "stumf-backups/old.txt").write_text("/opt/old-tool")
            said, looked = [], []
            k = keep.Keep(h, "/home/aj", Path(t), say=said.append)
            real, clock = k._exists, iter(range(0, 10 ** 6, 6))
            k._exists = lambda raw: (looked.append(raw), real(raw))[1]
            with mock.patch.object(keep.time, "time", side_effect=lambda: next(clock)):
                k.away()
            self.assertEqual(looked, [])                       # his own code, 6,000 times: not looked for on the drive once
            self.assertRegex(said[-1], r": 50%$")


class RealData(unittest.TestCase):
    """What a rehearsal with the real STUMF found."""

    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.h = Path(self.t.name) / "home"

    def tearDown(self):
        self.t.cleanup()

    def w(self, p, b=b"x"):
        f = self.h / p
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(b)

    def look(self):
        return keep.Keep(self.h, "/home/aj", Path(self.t.name) / "old").look()

    def test_a_stray_place_never_means_the_whole_drive(self):
        self.w(".stumf/a.bin2", b"\x00~//\x00 ~/// /home/aj// \x00")
        self.w("Documents/a.pdf")
        d = self.look()
        self.assertEqual(d["used"], [])
        self.assertEqual([x["path"] for x in d["remove"]], ["Documents"])

    def test_two_slashes_still_name_a_file(self):
        self.w(".stumf/a.json", b'"~//Documents/a b.pdf"')
        self.w("Documents/a b.pdf")
        self.assertEqual([x["path"] for x in self.look()["used"]], ["Documents/a b.pdf"])

    def test_his_code_saying_downloads_keeps_no_whole_folder_but_his_data_does(self):
        self.w("stumf/STUMF.v2/x.py", b'open("~/Downloads"); open("~/Downloads/kept.csv")')
        self.w("Downloads/kept.csv")
        self.w("Downloads/other.bin")
        self.assertEqual([x["path"] for x in self.look()["used"]], ["Downloads/kept.csv"])
        self.w(".stumf/config.json", b'{"watch": "~/Downloads"}')
        self.assertIn("Downloads", [x["path"] for x in self.look()["used"]])

    def test_names_are_found_as_before_only_faster(self):
        slow = re.compile(rb"(?i)[^" + keep.STOP + rb"]{1,160}?\.(?:pdf|md)(?![a-z0-9])")
        r = random.Random(4)
        words = [b"a", b"offer 12.pdf", b".pdf", b"see the file x.md", b"\n", b'"', b" ", b"/", b"A.PDF", b"q" * 170, b".pdfx", b"x.md.pdf", b"(", b"."]
        self.w("Documents/zzzzzz.pdf")
        for _ in range(400):
            blob = b"".join(r.choice(words) for _ in range(r.randrange(1, 14)))
            k = keep.Keep(self.h, "/home/aj")
            got = []

            class Names(dict):
                def __contains__(self, w):
                    got.append(w)
                    return True

                def __getitem__(self, w):
                    return []

                def __bool__(self):
                    return True
            k._by_name = Names()
            k._named = re.compile(rb"(?i)\.(?:pdf|md)(?![a-z0-9])")
            k.scan(blob, "x", "data")
            self.assertEqual(got, [m.group(0).lower() for m in slow.finditer(blob)], blob)

    def test_a_big_record_is_read_quickly(self):
        self.w("Documents/Letters/offer 12.docx")
        self.w(".stumf/big.jsonl", b"a long line of ordinary words that names nothing at all, again and again, " * 60000 + b" offer 12.docx")
        t = time.time()
        self.assertEqual([x["path"] for x in self.look()["unsure"]], ["Documents/Letters/offer 12.docx"])
        self.assertLess(time.time() - t, 3)


if __name__ == "__main__":
    unittest.main()
