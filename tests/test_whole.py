"""STUMF OS alone on a PC that never had it: which drives are offered, what is refused, and that nothing happens without the word."""
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from stumfos import onto, whole
from stumfos.common import Stop

G = 1 << 30


def part(n, start, size, fs="ntfs", **k):
    return {"path": f"/dev/mmcblk0p{n}", "type": "part", "start": start, "size": size, "fstype": fs, "uuid": f"u{n}", "partuuid": f"p{n}", **k}


def windows(size=58 * G, last=57 * G):
    return {"path": "/dev/mmcblk0", "type": "disk", "size": size, "model": None, "tran": None, "rm": False,
            "children": [part(1, 2048, 100 << 20, "vfat"), part(2, 206848, 16 << 20, None), part(3, 239616, last - (117 << 20))]}


class Drives(unittest.TestCase):
    def look(self, *d, stick="/dev/sda"):
        with mock.patch.object(whole.space, "blocks", return_value=list(d)), mock.patch.object(whole.live, "is_stick", lambda x: x["path"] == stick), mock.patch.object(whole, "_card", lambda p: p == "/dev/mmcblk1"), mock.patch.object(whole, "_lab", return_value=False):
            return [x["path"] for x in whole.drives()]

    def test_only_the_pcs_own_big_drives_are_offered(self):
        d = lambda p, size=64 * G, **k: {"path": p, "type": "disk", "size": size, "tran": None, "rm": False, **k}  # noqa: E731
        self.assertEqual(self.look(windows(), d("/dev/sda", tran="sata"), d("/dev/sdb", tran="usb"), d("/dev/sdc", rm=True), d("/dev/mmcblk1"), d("/dev/mmcblk0boot0"), d("/dev/nvme0n1", 8 * G), d("/dev/zram0"),
                                   d("/dev/loop0"), d("/dev/dm-0"), {**d("/dev/sr0"), "type": "rom"}), ["/dev/mmcblk0"])

    def test_free_room_is_found_and_nothing_else_is_called_free(self):
        gpt = mock.patch.object(whole, "run", return_value=subprocess.CompletedProcess([], 0, "gpt 512\n", ""))
        with gpt:
            self.assertLess(whole.gap(windows())[1] * 512, 2 * G)
            lo, n = whole.gap(windows(size=119 * G, last=60 * G))
            self.assertGreaterEqual(lo * 512, 60 * G - (1 << 20))
            self.assertLessEqual((lo + n) * 512, 119 * G - (1 << 20))
            self.assertEqual((lo % 2048, n % 2048), (0, 0))
        with mock.patch.object(whole, "run", return_value=subprocess.CompletedProcess([], 0, "dos 512\n", "")):
            self.assertEqual(whole.gap(windows(size=119 * G, last=60 * G)), (0, 0))


    def test_a_stopped_install_beside_windows_takes_only_its_own_parts_away(self):
        w = windows(size=119 * G, last=60 * G)
        lo = 60 * G // 512
        p = {"drive": "/dev/mmcblk0", "way": "beside", "start": lo, "room": 58 * G, "sign": whole.sign(w)}
        new = [part(4, lo, 1 * G, "vfat", partn=4), part(5, lo + 2097152, 50 * G, "btrfs", partn=5)]
        for kids, gone in ((new, ("4", "5")), ([], None), ([part(6, 4096, 1 << 20, partn=6)], None)):       # the last one isn't in the free room: not ours
            with mock.patch.object(whole.space, "blocks", return_value=[{**w, "children": [{**x, "partn": n} for n, x in enumerate(w["children"], 1)] + kids}]), mock.patch.object(whole, "run") as r:
                whole.uncut(p)
            did = [c.args for c in r.call_args_list if c.args[0] == "sfdisk"]
            self.assertEqual(did, [("sfdisk", "-q", "--delete", "/dev/mmcblk0", *gone)] if gone else [])


class Refused(unittest.TestCase):
    def on_it(self, d, tree):
        """The drive with `tree` as what every part of it shows when it's opened."""
        import tempfile
        with tempfile.TemporaryDirectory() as t:
            for x in tree:
                p = Path(t) / "look" / x
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text('{"whole": true}') if x.endswith(".json") else p.mkdir()
            with mock.patch.object(whole, "RUN", Path(t)), mock.patch.object(whole, "run", return_value=subprocess.CompletedProcess([], 0, "", "")):
                return whole.on_it(d)

    def one(self, fs):
        return {"path": "/dev/sda", "type": "disk", "size": 100 * G, "children": [part(1, 2048, 90 * G, fs)]}

    def test_a_pc_with_his_stumf_on_it_is_never_erased(self):
        for fs, where in (("btrfs", "home/aj/.stumf"), ("btrfs", "root/home/aj/.stumf"), ("ext4", "home/aj/.stumf"), ("ext4", "aj/.stumf"), ("ntfs", "Users/Aj/.stumf")):
            with self.assertRaisesRegex(Stop, "Your STUMF is on this PC"):
                self.on_it(self.one(fs), [where])
        with self.assertRaisesRegex(Stop, "STUMF OS is on this PC already"):
            self.on_it(self.one("btrfs"), ["stumfos/sys/f44-20261225-0101"])

    def test_what_cant_be_looked_into_is_refused(self):
        for fs in ("crypto_LUKS", "LVM2_member"):
            with self.assertRaises(Stop):
                self.on_it(self.one(fs), [])
        with mock.patch.object(whole, "run", return_value=subprocess.CompletedProcess([], 32, "", "")), mock.patch.object(whole, "RUN", Path("/tmp")), self.assertRaises(Stop):
            whole.on_it(self.one("btrfs"))

    def test_windows_is_named_and_a_laptop_made_this_way_can_be_made_again(self):
        self.assertEqual(self.on_it(self.one("ntfs"), ["Windows/System32"])["names"], ["Windows"])
        self.assertTrue(self.on_it(self.one("BitLocker"), [])["locked"])
        r = self.on_it(self.one("btrfs"), ["stumfos/whole.json", "stumfos/sys/f44-20261225-0101", "home/aj/.stumf"])
        self.assertTrue(r["again"])


class Talk(unittest.TestCase):
    def talk(self, *says, places=None):
        p = {"way": "alone", "drive": "/dev/mmcblk0", "model": "DG4064", "size": 58 * G, "sign": [1], "holds": ["Windows"], "people": [], "again": False, "locked": False}
        said, it = [], iter(says)
        w = onto.Words()
        w.say = lambda t="": said.append(t)
        w.ask = lambda q, kind="", **m: next(it, "")
        did = mock.Mock()
        did.return_value.erased = True
        did.return_value.listed = True
        did.return_value.win = ""
        with mock.patch.object(whole, "Path", lambda *_a: mock.Mock(is_dir=lambda: True)), mock.patch.object(whole, "battery", return_value=""), mock.patch.object(whole, "places", return_value=[p] if places is None else places), \
                mock.patch.object(whole, "Whole", did), mock.patch.object(whole, "note"), mock.patch.object(whole.live, "STICK", Path("/nowhere")):
            try:
                return whole.talk(w), did, "\n".join(said)
            except Stop as e:
                return str(e), did, "\n".join(said)

    def test_nothing_happens_without_the_exact_word(self):
        for says in ((), ("",), ("2",), ("1", ""), ("1", "Aj", "123"), ("1", "Aj", "good word", ""), ("1", "Aj", "good word", "erase"), ("1", "Aj", "good word", "YES"), ("1", "Aj", "good word", "ERASE ME")):
            r, did, _ = self.talk(*says)
            self.assertIn("Nothing was changed", r)
            did.assert_not_called()

    def test_the_word_starts_it_and_the_password_isnt_shown(self):
        r, did, said = self.talk("1", "Aj", "good word", "ERASE")
        self.assertEqual(r, 0)
        did.assert_called_once()
        self.assertNotIn("good word", said)
        self.assertIn("Everything on this drive goes for good", said)

    def test_no_drive_is_said_plainly(self):
        self.assertIn("no drive in this PC", self.talk(places=[])[0])


class Stick(unittest.TestCase):
    def test_a_stumf_that_doesnt_start_never_stops_the_install_of_an_emptied_drive(self):
        import json
        import tempfile
        with tempfile.TemporaryDirectory() as t:
            top, w = Path(t), whole.Whole.__new__(whole.Whole)
            home = top / "home/aj"
            for f in ("stumf/STUMF.v2/stumf.py", ".config/systemd/user/stumf.service", ".config/systemd/user/default.target.wants/stumf.service", "sys/v/etc/stumf-os/install.json"):
                p = (top if f.startswith("sys") else home) / f
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text("x")
            said = []
            w.name, w.version, w.say, w.v3_at, w.i, w.d = "aj", "v", said.append, str(home / "stumf/STUMF.v2"), {"v3": True, "whole": True}, mock.Mock(top=top, path=lambda v: top / "sys" / v)
            with mock.patch.object(whole.base.Install, "try_v3", return_value=["STUMF V3 doesn't start on it: x"]):
                self.assertEqual(w.try_v3(Path("/n")), [])
            self.assertFalse((home / "stumf").exists() or (home / ".config/systemd/user/stumf.service").exists() or (home / ".config/systemd/user/default.target.wants/stumf.service").exists())
            i = json.loads((top / "sys/v/etc/stumf-os/install.json").read_text())
            self.assertEqual((i["v3"], i["whole"], w.v3_at, len(said)), (False, True, "", 1))
            with mock.patch.object(whole.base.Install, "try_v3", side_effect=AssertionError):      # none on the stick: nothing to try
                self.assertEqual(w.try_v3(Path("/n")), [])


class Small(unittest.TestCase):
    def test_names(self):
        self.assertEqual([whole.login(x) for x in ("Aj", "Aj Sodaro", "J.R.", "1Anna", "Zoë", "123", "", "../x")], ["aj", "aj-sodaro", "j-r-", "anna", "zo", "", "", "x"])

    def test_a_wifi_from_the_stick_is_for_everybody(self):
        t = whole.known("[connection]\nid=Home\npermissions=user:stumf:;\n[wifi-security]\npsk=x\n")
        self.assertEqual(t, "[connection]\nid=Home\n[wifi-security]\npsk=x\n")

    def test_the_pcs_own_start_list(self):
        out = "BootOrder: 0000,0001,0002\nBoot0000* Windows Boot Manager\tHD(1,GPT,AAAA-1,0x800,0x32000)/File(\\EFI\\Microsoft\\Boot\\bootmgfw.efi)\nBoot0001* UEFI: USB\tPciRoot(0x0)\nBoot0002* STUMF OS\tHD(1,GPT,dead)\n"
        with mock.patch.object(whole, "run", return_value=subprocess.CompletedProcess([], 0, out, "")) as r, mock.patch.object(whole.shutil, "which", return_value="/x"):
            self.assertTrue(whole.firmware("/dev/mmcblk0", {"partn": 1}, ["aaaa-1", ""]))
        c = [x.args for x in r.call_args_list]
        self.assertEqual([x[3] for x in c if x[-1] == "-B"], ["0000", "0002"])
        self.assertIn(("efibootmgr", "-q", "-c", "-d", "/dev/mmcblk0", "-p", "1", "-L", "STUMF OS", "-l", "\\EFI\\fedora\\shimx64.efi"), c)


if __name__ == "__main__":
    unittest.main()
