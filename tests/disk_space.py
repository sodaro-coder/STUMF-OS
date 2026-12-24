"""Making room, on a real (small) drive with a real btrfs: two Fedoras, another Linux on its own partition, scattered papers. Needs root and
loop devices, so it's run by CI and by hand:  sudo python3 -m unittest tests.disk_space"""
import gzip
import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from stumfos import boot, common, keep, space
from tests.test_keep import home as papers

V = "f44-20261224-0101"
U = "11111111-2222-3333-4444-55555555{:04d}"


def sh(*a, **k):
    return subprocess.run([str(x) for x in a], check=True, capture_output=True, text=True, **k).stdout


@unittest.skipUnless(os.geteuid() == 0 and shutil.which("mkfs.btrfs"), "needs root")
class Space(unittest.TestCase):
    N = 0

    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.t = Path(t.name)
        Space.N += 1
        self.uuid = U.format(Space.N)
        img = self.t / "pc.img"
        sh("truncate", "-s", "3G", img)
        sh("sfdisk", "-q", img, input="label: gpt\nsize=64M,type=U\nsize=128M,type=L\nsize=1500M,type=L\nsize=700M,type=L\nsize=300M,type=L\n")
        self.loop = sh("losetup", "-fP", "--show", img).strip()
        self.addCleanup(lambda: subprocess.run(["losetup", "-d", self.loop]))
        p = lambda n: f"{self.loop}p{n}"  # noqa: E731
        subprocess.run(["partx", "-u", self.loop], capture_output=True)
        for _ in range(50):
            if os.path.exists(p(5)):
                break
            time.sleep(.1)
        self.bu = "22222222-2222-3333-4444-55555555%04d" % Space.N
        sh("mkfs.vfat", p(1)), sh("mkfs.ext4", "-q", "-U", self.bu, p(2)), sh("mkfs.btrfs", "-q", "-f", "-U", self.uuid, p(3)), sh("mkfs.ext4", "-q", "-L", "mint", p(4)), sh("mkfs.ext4", "-q", "-L", "stuff", p(5))
        m = self.t / "m"
        m.mkdir()
        w = lambda f, x="x": (f.parent.mkdir(parents=True, exist_ok=True), f.write_text(x))  # noqa: E731
        sh("mount", p(4), m)
        w(m / "usr/lib/os-release", 'PRETTY_NAME="Mint 22"\n')
        sh("umount", m), sh("mount", p(5), m)
        w(m / "my things/a.txt")
        sh("umount", m), sh("mount", p(2), m)
        w(m / "grub2/grub.cfg", "# Fedora\n### custom.cfg\n")
        w(m / "loader/entries/x-6.1.conf")
        w(m / "vmlinuz-6.1")
        boot.env_write(m / "grub2/stumf-os.env", {"stumf_good": V})
        sh("umount", m), sh("mount", p(3), m)
        for s in ("root", "home", "root00", "home00", "varx"):
            sh("btrfs", "subvolume", "create", m / s)
        for s in ("root", "root00"):
            w(m / s / "usr/lib/os-release", 'PRETTY_NAME="Fedora Linux 43 (Workstation)"\n')
            w(m / s / "usr/big", "y" * 20_000_000)
            w(m / s / "etc/hostname", "beelink")
        sh("btrfs", "subvolume", "create", m / "root00/var-lib-machines")
        w(m / "root/var/lib/tailscale/tailscaled.state", '{"key": "same-name"}')
        h = papers(self.t / "x")
        shutil.copytree(h, m / "home/aj", symlinks=True)
        w(m / "home/aj/Videos/big.mp4", "z" * 60_000_000)
        w(m / "root/opt/stumf-voice/voice.onnx", "v")
        w(m / "home00/bob/.bashrc")
        w(m / "home00/bob/Documents/old.doc", "o" * 5_000_000)
        (m / "stumfos/sys").mkdir(parents=True)
        (m / "stumfos/home-undo").mkdir()
        sh("btrfs", "subvolume", "create", m / f"stumfos/sys/{V}"), sh("btrfs", "subvolume", "create", m / "stumfos/var")
        k = m / f"stumfos/sys/{V}/usr/lib/modules/6.1"
        w(k / "vmlinuz")
        w(k / "initramfs.img", "i" * 1_100_000)
        w(m / f"stumfos/sys/{V}/etc/fstab", f"UUID={self.uuid} / btrfs x 0 0\nUUID={self.uuid} /var/lib/tailscale btrfs subvol=root 0 0\n")
        self.i = {"btrfs_uuid": self.uuid, "boot_uuid": self.bu, "grub_dir": "grub2", "root_subvol": "root", "home_subvol": "home", "home_target": "/home", "var_subvol": "root", "var_target": "/", "tailscale": "var/lib/tailscale",
                  "user": "aj", "uid": 1000, "home_path": "/home/aj", "home_at": str(self.t / "h/aj")}
        w(m / f"stumfos/sys/{V}/etc/stumf-os/install.json", json.dumps(self.i))
        sh("btrfs", "subvolume", "snapshot", "-r", m / "home", m / "stumfos/home-undo/20261224-010101_hourly")
        sh("umount", m)
        (self.t / "h").mkdir()
        sh("mount", "-o", "subvol=home", p(3), self.t / "h")
        self.addCleanup(lambda: subprocess.run(["umount", self.t / "h"]))
        for f in (("RUN", self.t / "run"), ("VAR", self.t / "var")):
            for mod in (space, boot, common):
                if hasattr(mod, f[0]):
                    q = mock.patch.object(mod, *f)
                    q.start()
                    self.addCleanup(q.stop)
        for n, f in (("STATE", "space.json"), ("LOOK", "look.json"), ("LISTS", "lists")):
            q = mock.patch.object(space, n, self.t / "var" / f)
            q.start()
            self.addCleanup(q.stop)
        for q in (mock.patch.object(common, "HISTORY", self.t / "var/history.jsonl"), mock.patch.dict(boot.PC, self.i), mock.patch.object(space, "quiet", lambda: __import__("contextlib").nullcontext()), mock.patch.object(space, "firmware", lambda g: None)):
            q.start()
            self.addCleanup(q.stop)
        self.h = self.t / "h/aj"

    def drive(self, f):
        with boot.disk() as d:
            return f(d)

    def tree(self):
        return {str(p.relative_to(self.h)): keep.fingerprint(p) for p in keep._walk(self.h)}

    def yes(self, **k):
        lk = space.look()
        ids = [x["id"] for x in lk["systems"] if x["pick"]]
        space.confirm(lk["id"], True, ids, **k)
        return lk

    def test_everything_he_uses_stays_and_the_rest_goes(self):
        lk = space.look()
        by = {x["name"]: x for x in lk["systems"]}
        self.assertEqual({n: x["pick"] for n, x in by.items()}, {"Fedora Linux 43 (Workstation)": True, "The home folder of another system (bob)": True, "An empty part (varx)": True, "Mint 22": True, "Something else (stuff)": False})
        self.assertFalse([x for x in lk["systems"] if "stumfos" in str(x.get("path"))])
        before, free = self.tree(), lk["free"]
        self.yes()
        (self.h / "Videos/new one.mp4").write_text("made after he looked")
        (self.h / "Music/song.mp3").write_text("changed after he looked")
        r = space.go(lambda t: None)
        self.assertEqual(r["phase"], "done", r)
        after = self.tree()
        for x in ("Documents/lease signed.pdf", "Documents/Letters/offer 12.docx", "Work/été.txt", "Downloads/sellers list.csv", "Downloads/Invoice 0042.pdf", "Desktop/logo final.png", "Projects/roof site/a.css", "Scans/linked.pdf", "Notes/idea.md",
                  ".stumf/config.json", ".stumf/memory.db", ".ssh/id_ed25519", ".config/google-chrome/Default/Cookies", "stumf/STUMF.v2/stumf.py", "STUMF-backup.zip"):
            self.assertEqual(after.get(x), before[x], x)
        for x in ("Documents/old taxes.pdf", "Downloads/game.iso", "Pictures/2025/beach.jpg", "Videos/big.mp4", "Projects/other/readme.md"):
            self.assertNotIn(x, after)
        self.assertIn("Videos/new one.mp4", after)
        self.assertIn("Music/song.mp3", after)
        self.assertTrue((self.h / "Documents").is_dir())
        self.assertEqual((self.h / "stumf-from-fedora/opt/stumf-voice/voice.onnx").read_text(), "v")

        def look(d):
            self.assertEqual(sorted(x.name for x in d.top.iterdir()), ["home", "stumfos"])
            self.assertEqual(list((d.base / "home-undo").iterdir()), [])
            self.assertEqual((d.base / "var/lib/tailscale/tailscaled.state").read_text(), '{"key": "same-name"}')
            self.assertNotIn("tailscale", (d.path(V) / "etc/fstab").read_text())
            self.assertTrue(json.loads((d.path(V) / "etc/stumf-os/install.json").read_text())["only"])
            self.assertEqual((d.grub / "grub.cfg").read_text(), space.OWN)
            self.assertEqual(d.env()["stumf_default"], "1")
            self.assertEqual(list((d.grub.parent / "loader/entries").iterdir()), [])
        self.drive(look)
        self.assertGreater(r["result"]["free"] - free, 700_000_000)
        self.assertEqual(r["result"]["put_back"] + r["result"]["keys_missing"] + r["result"]["databases_missing"], [])
        self.assertEqual(sh("blkid", "-p", "-s", "LABEL", "-o", "value", self.loop + "p5").strip(), "stuff")
        self.assertIn("TYPE=btrfs", sh("blkid", "-p", "-o", "export", self.loop + "p4"))

    def test_what_he_does_not_tick_still_starts(self):
        def entry(d):
            e = d.grub.parent / "loader/entries"
            (e / "a-main.conf").write_text("options root=UUID=x ro rootflags=subvol=root rhgb\n")
            (e / "b-other.conf").write_text("options root=UUID=x ro rootflags=subvol=root00 rhgb\n")
        self.drive(entry)
        see = lambda d: ((d.grub / "grub.cfg").read_text() == space.OWN, sorted(x.name for x in (d.grub.parent / "loader/entries").iterdir()), (d.grub.parent / "vmlinuz-6.1").exists(),  # noqa: E731
                         bool(json.loads((d.path(V) / "etc/stumf-os/install.json").read_text()).get("only")), "tailscale" in (d.path(V) / "etc/fstab").read_text(), sorted(x.name for x in d.top.iterdir()))

        def tick(*names):
            lk = space.look()
            space.confirm(lk["id"], False, [x["id"] for x in lk["systems"] if x["name"] in names or x.get("path") in names])
            self.assertEqual(space.go(lambda t: None)["phase"], "done")
            return self.drive(see)
        old = self.drive(see)
        self.assertEqual(tick("varx"), (*old[:5], [x for x in old[5] if x != "varx"]))              # only an empty part: everything still starts as before
        own, entries, kernel, only, ts, _ = tick("root")                                          # his Fedora goes, another system stays
        self.assertEqual((own, entries, kernel, only, ts), (False, ["b-other.conf", "x-6.1.conf"], True, True, False))
        self.assertEqual(self.drive(lambda d: d.env()["stumf_default"]), "1")

    def test_the_power_goes_at_every_phase(self):
        before = self.tree()
        self.yes()

        class Out(Exception):
            pass
        for p in space.PHASES:
            real = {"files": "remove_files"}.get(p, p)
            orig = getattr(space.Work, real)

            def half(w, orig=orig, real=real):
                if real in ("systems", "remove_files"):          # part of the work is done when it happens
                    if real == "systems":
                        s = w.s["systems"]
                        w.s["systems"] = s[:1]
                        orig(w)
                        w.s["systems"] = s
                    else:
                        orig(w)
                raise Out
            with mock.patch.object(space.Work, real, half), self.assertRaises(Out):
                space.go(lambda t: None)
            self.assertEqual(json.loads((self.t / "var/space.json").read_text())["phase"], p)
        r = space.go(lambda t: None)
        self.assertEqual(r["phase"], "done")
        after = self.tree()
        for x in (".stumf/config.json", ".stumf/memory.db", "Documents/lease signed.pdf", "Downloads/sellers list.csv"):
            self.assertEqual(after[x], before[x])
        self.assertNotIn("Videos/big.mp4", after)
        self.assertEqual(self.drive(lambda d: sorted(x.name for x in d.top.iterdir())), ["home", "stumfos"])

    def test_a_damaged_file_stops_it_before_anything_goes(self):
        self.yes()
        (self.h / ".stumf/config.json").write_text('{"groq_api_key": ')
        before = self.tree()
        with self.assertRaises(common.Stop) as e:
            space.go(lambda t: None)
        self.assertIn(".stumf/config.json", str(e.exception))
        self.assertEqual(self.tree(), before)
        self.assertEqual(len(self.drive(lambda d: list(d.top.iterdir()))), 6)
        s = json.loads((self.t / "var/space.json").read_text())
        self.assertEqual(s["phase"], "stopped")
        self.assertIn("home-undo", s["damaged"][0]["copy"])
        self.assertEqual(space.mend([".stumf/config.json"]), [".stumf/config.json"])
        self.assertEqual(keep.opens(self.h / ".stumf/config.json"), "")

    def test_no_room_for_the_second_copy(self):
        self.yes()
        before = self.tree()
        with mock.patch.object(space.shutil, "copy2", side_effect=OSError(28, "No space left on device")), mock.patch.object(space, "run", side_effect=lambda *a, **k: subprocess.CompletedProcess(a, 1, "", "no room") if a[0] == "cp" else common.run(*a, **k)):
            with self.assertRaises(common.Stop):
                space.go(lambda t: None)
        self.assertEqual(self.tree(), before)
        self.assertEqual(len(self.drive(lambda d: list(d.top.iterdir()))), 6)

    def test_a_list_can_not_be_bent(self):
        lk = space.look()
        with self.assertRaises(common.Stop):
            space.confirm(lk["id"], True, ["folder:home"])
        with self.assertRaises(common.Stop):
            space.confirm("20200101-000000-aaaaaa", True, [])
        space.confirm(lk["id"], True, [x["id"] for x in lk["systems"] if x["pick"]])
        s = json.loads((self.t / "var/space.json").read_text())
        for bad in ("home", "stumfos", "stumfos/var", "../x", ""):
            s2 = {**s, "phase": "systems", "systems": [{"id": "folder:" + bad, "path": bad, "name": bad, "kind": "system", "size": 1}]}
            (self.t / "var/space.json").write_text(json.dumps(s2))
            with self.assertRaises(common.Stop, msg=bad):
                space.go(lambda t: None)
        with gzip.open(self.t / f"var/lists/{lk['id']}.gz", "wt") as f:          # a list that names STUMF's own things, or places outside
            for x in (".stumf/config.json", "../bob/x", "Documents/lease signed.pdf", "/etc/passwd"):
                p = self.h / x
                st = p.lstat() if p.exists() else os.lstat("/etc/passwd")
                f.write(json.dumps([x, st.st_size, st.st_mtime_ns]) + "\n")
        (self.t / "var/space.json").write_text(json.dumps({**s, "phase": "files", "systems": []}))
        before = self.tree()
        with mock.patch.object(space.Work, "proof", lambda w: None):
            space.go(lambda t: None)
        self.assertEqual(self.tree(), before)
        self.assertTrue(os.path.exists("/etc/passwd"))


if __name__ == "__main__":
    unittest.main()
