"""This PC in numbers (stumfos/device.py), on made-up PCs: a folder with the kernel's own files in it. And what the PC is for."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from stumfos import daemon, device, home, live
from stumfos.common import Stop

IDS = """# made up from the real list
1002  Advanced Micro Devices, Inc. [AMD/ATI]
\t1636  Renoir [Radeon RX Vega 6 (Ryzen 4000/5000 Mobile Series)]
\t1900  Phoenix3
\t73bf  Navi 21 [Radeon RX 6800/6800 XT / 6900 XT]
\t9874  Wani [Radeon R5/R6/R7 Graphics]
10de  NVIDIA Corporation
\t1c82  GP107 [GeForce GTX 1050 Ti]
\t2520  GA106M [GeForce RTX 3060 Mobile / Max-Q]
\t2684  AD102 [GeForce RTX 4090]
\t2757  GN21-X11 [GeForce RTX 4090 Laptop GPU]
8086  Intel Corporation
\t4e55  JasperLake [UHD Graphics]
\t56a0  DG2 [Arc A770]
\t7d55  Meteor Lake-P [Intel Arc Graphics]
\t9a49  TigerLake-LP GT2 [Iris Xe Graphics]
ffff  Illegal Vendor ID
"""


def pc(root, name="Some CPU", cores=(3.0,), smt=1, flags="sse4_2", kb=8_000_000, gpus=(), chassis=3, battery="", mains="", sockets=1, freq=True, offline=0, dmesg="", mhz=0, topology=True):
    """`cores`: the GHz of each core."""
    root = Path(root)

    def w(p, t):
        (root / p).parent.mkdir(parents=True, exist_ok=True)
        (root / p).write_text(str(t) + "\n")
    n = 0
    info = []
    for s in range(sockets):
        for c, ghz in enumerate(cores):
            for _ in range(smt if isinstance(smt, int) else smt[c]):
                at = f"sys/devices/system/cpu/cpu{n}"
                info.append(f"processor\t: {n}\nmodel name\t: {name}\ncpu MHz\t\t: {mhz or ghz * 1000 / 3:.3f}\nflags\t\t: fpu {flags}\n")
                if topology:
                    w(f"{at}/topology/core_id", c)
                    w(f"{at}/topology/physical_package_id", s)
                    if freq:
                        w(f"{at}/cpufreq/cpuinfo_max_freq", int(ghz * 1e6))
                n += 1
    for i in range(offline):
        w(f"sys/devices/system/cpu/cpu{n + i}/online", 0)
    w("sys/devices/system/cpu/cpuidle/current_driver", "x")
    w("proc/cpuinfo", "\n".join(info))
    w("proc/meminfo", f"MemTotal:       {kb} kB\nMemFree: 1 kB")
    w("usr/share/hwdata/pci.ids", IDS)
    w("sys/class/dmi/id/chassis_type", chassis)
    w("var/log/dmesg", dmesg)
    for i, (v, d, more) in enumerate(gpus):
        bus = f"0000:0{i + 1}:00.0"
        at = f"sys/bus/pci/devices/{bus}"
        w(f"{at}/class", "0x030000")
        w(f"{at}/vendor", v)
        w(f"{at}/device", d)
        for k, x in more.items():
            w(f"{at}/{k}", x)
        (root / f"sys/class/drm/card{i}").mkdir(parents=True)
        (root / f"sys/class/drm/card{i}/device").symlink_to(root / at)
        (root / f"sys/class/drm/card{i}-DP-1").mkdir()
    w("sys/bus/pci/devices/0000:00:1f.0/class", "0x060100")
    if battery:
        w("sys/class/power_supply/BAT0/type", "Battery")
        w("sys/class/power_supply/BAT0/status", battery)
        w("sys/class/power_supply/hidpp_battery_0/type", "Battery")
    if mains != "":
        w("sys/class/power_supply/AC/type", "Mains")
        w("sys/class/power_supply/AC/online", mains)
    return root


AVX2 = "sse4_2 avx avx2 fma f16c"


class Hardware(unittest.TestCase):
    def of(self, **kw):
        with tempfile.TemporaryDirectory() as t:
            d = device.read(pc(t, **kw))
        return d, device.tier(d)

    def test_the_owners_two_pcs(self):
        d, t = self.of(name="Intel(R) Celeron(R) N5095 @ 2.00GHz", cores=[2.9] * 4, kb=16_148_000, gpus=[("0x8086", "0x4e55", {})])
        self.assertEqual((d["cpu"], d["cores"], d["threads"], d["ghz"], t, device.points(d)), ("Intel Celeron N5095", 4, 4, 2.9, "fine", 11.6))
        self.assertEqual((d["gpus"][0]["name"], d["gpus"][0]["shared"], d["laptop"], d["ac"], "avx" in d["flags"]), ("UHD Graphics", True, False, True, False))
        d, t = self.of(name="Intel(R) Core(TM) i3-5005U CPU @ 1.80GHz", cores=[1.8] * 2, smt=2, flags="sse4_2 avx", kb=3_880_000, chassis=10, battery="Discharging", mains=0)
        self.assertEqual((d["cores"], d["threads"], device.points(d), t, d["laptop"], d["ac"]), (2, 4, 5.6, "fine", True, False))
        self.assertEqual(device.LINES[t], "Managing system efficiently.")

    def test_weak(self):
        for kw in (dict(cores=[1.44] * 4, kb=1_900_000), dict(cores=[1.6] * 2, kb=8_000_000), dict(cores=[3.4] * 4, flags=AVX2, kb=3_100_000)):
            self.assertEqual(self.of(**kw)[1], "weak", kw)
        self.assertEqual(device.LINES["weak"], "I can barely breathe here.")

    def test_strong(self):
        d, t = self.of(name="AMD Ryzen 7 5800X 8-Core Processor", cores=[4.85] * 8, smt=2, flags=AVX2, kb=32_800_000, gpus=[("0x1002", "0x73bf", {"mem_info_vram_total": 16 << 30})])
        self.assertEqual((t, d["cpu"], device.video_mb(d), d["gpus"][0]["shared"]), ("strong", "AMD Ryzen 7 5800X", 16384, False))
        # no card at all, but a big processor and memory
        self.assertEqual(self.of(cores=[4.5] * 8, smt=2, flags=AVX2, kb=24_600_000)[1], "strong")
        # a gaming laptop: the size of its card is only in the kernel's words, or in the table
        for dmesg in ("nouveau 0000:01:00.0: fb: 6144 MiB GDDR6", "nouveau 0000:01:00.0: DRM: VRAM: 6144 MiB", ""):
            d, t = self.of(cores=[4.5] * 6 + [3.3] * 4, smt=[2] * 6 + [1] * 4, flags=AVX2, kb=16_100_000, chassis=10, battery="Full", mains=1, dmesg=dmesg, gpus=[("0x8086", "0x9a49", {}), ("0x10de", "0x2520", {})])
            self.assertEqual((t, device.video_mb(d), d["cores"], d["threads"], d["ghz"], d["laptop"], d["ac"], d["gpus"][0]["maker"]), ("strong", 6144, 10, 16, 4.02, True, True, "NVIDIA"), dmesg)
        self.assertEqual(device.LINES["strong"], "Now this is hardware. I like this feeling.")

    def test_beast(self):
        d, t = self.of(cores=[5.7] * 16, smt=2, flags=AVX2 + " avx512f", kb=65_800_000, gpus=[("0x1002", "0x1900", {"mem_info_vram_total": 512 << 20}), ("0x10de", "0x2684", {})])
        self.assertEqual((t, device.video_mb(d), [g["shared"] for g in d["gpus"]]), ("beast", 24576, [False, True]))
        self.assertEqual(self.of(cores=[5.7] * 16, smt=2, flags=AVX2, kb=65_800_000)[1], "beast")               # 64 GB, as the kernel counts them
        self.assertEqual(self.of(cores=[3.0] * 24, smt=2, sockets=2, kb=32_000_000)[1], "beast")               # an old server: 96 threads
        self.assertEqual(device.LINES["beast"], "Dear god I can BREATHE. THIS IS POWER.")

    def test_memory_that_is_borrowed_never_counts(self):
        d, t = self.of(cores=[4.2] * 8, smt=2, flags=AVX2, kb=16_000_000, gpus=[("0x1002", "0x1636", {"mem_info_vram_total": 16 << 30}), ("0x8086", "0x7d55", {})])
        self.assertEqual((device.video_mb(d), t, all(g["shared"] for g in d["gpus"])), (0, "fine", True))

    def test_cards_by_name(self):
        for v, i, mb in (("0x8086", "0x56a0", 8192 * 1), ("0x10de", "0x1c82", 4096), ("0x10de", "0x2757", 16384), ("0x10de", "0x9999", 0)):
            self.assertEqual(device.video_mb(self.of(gpus=[(v, i, {})])[0]), mb, i)

    def test_odd_pcs(self):
        d, t = self.of(name="QEMU Virtual CPU version 2.5+", cores=[2.1] * 2, sockets=2, freq=False, mhz=2095.1, gpus=[("0x1af4", "0x1050", {})])
        self.assertEqual((d["cores"], d["ghz"], d["gpus"][0]["shared"], d["gpus"][0]["name"], t), (4, 2.1, True, "Simple graphics", "fine"))
        self.assertEqual(self.of(cores=[2.0] * 4, offline=4)[0]["threads"], 4)
        self.assertEqual(self.of(name="Intel(R) Xeon(R) CPU E5-2680 v4 @ 2.40GHz", cores=[2.4] * 4, freq=False, topology=False, mhz=1200)[0]["ghz"], 2.4)
        with tempfile.TemporaryDirectory() as t:                                   # nothing readable at all
            d = device.read(t)
            self.assertEqual((device.tier(d), d["ram_mb"], d["gpus"], d["laptop"], d["ac"]), ("weak", 0, [], False, True))
            self.assertTrue(device.facts(d) and device.summary(d))

    def test_a_plugged_in_laptop_that_doesnt_charge(self):
        d, _ = self.of(chassis=1, battery="Not charging", mains=1)
        self.assertEqual((d["laptop"], d["ac"]), (True, True))

    def test_nothing_that_names_anybody(self):
        with tempfile.TemporaryDirectory() as t:
            pc(t, gpus=[("0x10de", "0x2684", {})])
            for n in ("product_uuid", "board_serial", "product_serial"):
                (Path(t) / "sys/class/dmi/id" / n).write_text("SECRET-77")
            self.assertNotIn("SECRET", json.dumps(device.read(t)))
            a = device._number("seen", Path(t))
            self.assertNotIn("SECRET", a)
            self.assertEqual(a, device._number("seen", Path(t)))
            self.assertNotEqual(a, device._number("id", Path(t)))
            (Path(t) / "sys/class/dmi/id/board_serial").write_text("ANOTHER-1")
            self.assertNotEqual(a, device._number("seen", Path(t)))

    def test_plain_words(self):
        d, _ = self.of(cores=[3.0] * 2, smt=2, kb=3_880_000, gpus=[("0x10de", "0x2684", {})])
        self.assertIn(("Cores", "2 cores, 4 threads, 3.0 GHz"), device.facts(d))
        self.assertIn(("Graphics", "GeForce RTX 4090, 24 GB of its own"), device.facts(d))
        self.assertEqual([device.gb(x) for x in (1800, 3788, 7900, 15770, 24564, 64300, 11264)], ["2 GB", "4 GB", "8 GB", "16 GB", "24 GB", "64 GB", "11 GB"])


class Purpose(unittest.TestCase):
    """Whose PC it is, and that nothing of the owner's stays on somebody else's."""

    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        r = Path(self.t.name)
        self.home, self.var, self.run, self.inst = r / "home", r / "var", r / "run", r / "install.json"
        for p in (self.home, self.var, self.run):
            p.mkdir()
        self.live = False
        for m in (mock.patch.dict(os.environ, {"HOME": str(self.home), "XDG_RUNTIME_DIR": str(self.run)}), mock.patch.object(device, "VAR", self.var), mock.patch.object(device, "RUN", self.run),
                  mock.patch.object(device, "INSTALL", self.inst), mock.patch.object(home, "INSTALL", self.inst), mock.patch.object(live, "INSTALL", self.inst), mock.patch.object(device, "argument", lambda line=None: self.arg),
                  mock.patch.object(live, "is_live", lambda: self.live), mock.patch.object(home, "is_live", lambda: self.live), mock.patch.object(home, "sysd", return_value=0), mock.patch.object(home, "run"),
                  mock.patch.object(device, "note"), mock.patch.object(live, "note"), mock.patch.object(device, "_owners_home", lambda: self.home)):
            m.start()
            self.addCleanup(m.stop)
        self.arg = ""

    def install(self, **kw):
        self.inst.write_text(json.dumps(kw))

    def test_modes(self):
        self.install(whole=True)
        self.assertEqual(device.mode(), "")
        self.arg = "guest"
        self.assertEqual(device.mode(), "guest")
        self.arg = ""
        device.keep(mode="admin")
        self.assertEqual(device.mode(), "admin")
        self.install(user="a", v3=True)
        self.assertEqual(device.mode(), "home")
        with self.assertRaises(Stop):
            device.keep(mode="boss")

    def test_the_startup_menus_word(self):
        import importlib.util
        s = importlib.util.spec_from_file_location("stumfos.device_again", device.__file__)
        m = importlib.util.module_from_spec(s)
        s.loader.exec_module(m)
        self.assertEqual([m.argument(x) for x in ("root=x stumf.mode=guest quiet", "stumf.mode=admin", "stumf.mode=boss", "xstumf.mode=guest", "quiet")], ["guest", "admin", "", "", ""])

    def test_the_number_is_made_once(self):
        a = device.number()
        self.assertRegex(a, r"^[0-9a-f]{8}$")
        device.keep(said="2026-12-29 17:05", tier="fine")
        self.assertEqual((device.number(), device.state()["said"], device.state()["tier"]), (a, "2026-12-29 17:05", "fine"))

    def test_names_and_the_one_paired_before(self):
        self.install(whole=True)
        with mock.patch.object(device, "kind", return_value="PC"):
            n = device.device_name()
            self.assertRegex(n, r"^STUMF OS PC [0-9a-f]{8}$")
            self.assertEqual((device.host_name(), n), ("stumf-os-pc-" + n[-8:], device.device_name()))
        device.file().unlink()
        home.keep({"at": {"name": "x"}, "cookie": "S"})                      # as the version before wrote it: signed in, without a name
        self.assertEqual((device.device_name(), device.host_name()), ("STUMF OS laptop", "stumf-os-laptop"))
        home.keep({})
        self.assertEqual(device.device_name(), "STUMF OS laptop")           # and it keeps it after signing out

    def test_a_pc_becomes_somebody_elses_and_nothing_of_his_stays(self):
        self.install(whole=True)
        home.keep({"at": {"name": "x", "dns": "x", "ip": "127.0.0.1", "port": 1}, "cookie": "S"})
        for p in (home.folder() / "STUMF.v2/stumf.py", self.home / ".config/stumf-node/node.json", self.home / ".stumf/config.json", self.home / "Documents/mine.txt"):
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("x")
        (home.folder() / "on").touch()
        self.assertEqual(device.mode(), "admin")
        device.guest()
        left = [str(p.relative_to(self.home)) for p in self.home.rglob("*") if p.is_file()]
        self.assertEqual((device.mode(), left, home.kept()), ("guest", ["Documents/mine.txt"], {}))
        self.assertIn(mock.call("--no-block", "restart", "stumf-desktop.service"), home.sysd.call_args_list)
        self.assertNotIn(mock.call("restart", home.HELPER), home.sysd.call_args_list)

    def test_the_pc_stumf_lives_on_never_becomes_one(self):
        self.install(user="a", v3=True)
        (self.home / ".stumf/memory").mkdir(parents=True)
        with self.assertRaises(Stop):
            device.guest()
        self.assertFalse(device.job(1000, {"mode": "guest"})["ok"])
        self.assertTrue((self.home / ".stumf/memory").is_dir())

    def test_a_stick_with_his_zip_in_somebody_elses_pc(self):
        self.live = True
        stick = Path(self.t.name) / "stick"
        stick.mkdir()
        import zipfile
        with zipfile.ZipFile(stick / "STUMF.v2-MAIN-BRANCH.zip", "w") as z:
            for n in ("stumf.py", "launcher.py"):
                z.writestr("S/" + n, "1")
        from contextlib import contextmanager

        @contextmanager
        def files(write=False):
            yield stick
        with mock.patch.object(live, "stick_files", files), mock.patch.object(live, "WHY", self.run / "why.json"), mock.patch.object(live, "write_text"):
            self.arg = "guest"
            device.at_start()
            self.assertTrue(live.place(self.home))
            self.assertEqual((json.loads((self.run / "why.json").read_text()), (self.home / "stumf").exists()), ({"why": "", "left": "STUMF.v2-MAIN-BRANCH.zip"}, False))
            self.assertRegex(device.state()["name"], r"^STUMF OS (PC|laptop) [0-9a-f]{8}$")
            # without that word he is loaded, and a later "somebody else's" takes him off again
            self.arg = ""
            device.at_start()
            self.assertEqual(live.place(self.home), "")
            self.assertEqual(device.mode(), "home")
            device.guest()
            self.assertEqual((device.mode(), (self.home / "stumf").exists(), json.loads(self.inst.read_text())["v3"]), ("guest", False, False))

    def test_a_stick_knows_the_pcs_it_has_met(self):
        self.live = True
        stick = Path(self.t.name) / "stick"
        stick.mkdir()
        from contextlib import contextmanager

        @contextmanager
        def files(write=False):
            yield stick
        with mock.patch.object(live, "stick_files", files), mock.patch.object(device, "_number", lambda what: {"seen": "ab" * 32, "id": "cd" * 32}[what]):
            device.at_start()
            self.assertEqual((device.state()["said"], device.number()), ("", "cdcdcdcd"))
            device.remember()
            device.remember()
            self.assertEqual((stick / device.SEEN).read_bytes(), b"ab" * 16 + b"\r\n")
            device.at_start()
            self.assertTrue(device.state()["said"])

    def test_a_guest_from_a_stick_links_itself_and_stays_stopped_where_it_was_stopped(self):
        from contextlib import contextmanager
        from stumfos import lend
        self.live = True
        stick, pc, full = Path(self.t.name) / "stick", ["1"], [False]
        stick.mkdir()
        word, who = "R8EF-CTWC-GCWS", "ab" * 32

        @contextmanager
        def files(write=False):
            if write and full[0]:
                raise Stop("The stick can't be written to")
            yield stick
        told = []
        with mock.patch.object(live, "stick_files", files), mock.patch.object(device, "_number", lambda what: __import__("hashlib").sha256((what + pc[0]).encode()).hexdigest()), \
                mock.patch.object(lend, "tell", lambda timeout=0, **d: told.append(d) or {"ok": True}), mock.patch.object(lend, "VAR", self.run / "lend"):
            self.arg = "guest"
            device.at_start()
            self.assertFalse((self.run / "link").exists() or (self.run / "stick.json").exists())       # nothing on the stick yet
            self.assertTrue(device.job(1000, {"stopped": False, "link": word})["ok"])
            self.assertEqual((stick / device.LINK).read_bytes(), f"STUMF link {word}\r\n".encode())
            (self.run / "lend").mkdir()
            (self.run / "lend/paired.json").write_text(json.dumps({"id": who}))
            device.job(1000, {"linked": True})                               # his STUMF came: the desk of the next PCs opens for him alone
            self.assertEqual((stick / device.LINK).read_text().split(), ["STUMF", "link", word, who])
            pc[0] = "2"                                                      # the next PC: nothing typed
            device.at_start()
            self.assertEqual((self.run / "link").read_text(), f"STUMF link {word} {who}\n")
            self.assertEqual((self.run / "link").stat().st_mode & 0o777, 0o600)
            self.assertTrue(device.job(1000, {"stopped": True})["ok"])       # Stop and remove there
            (self.run / "link").unlink()
            device.at_start()
            self.assertFalse((self.run / "link").exists() or device.line())
            device.job(1000, {"mode": "guest"})
            self.assertEqual(told, [])
            pc[0] = "1"
            device.at_start()
            self.assertTrue((self.run / "link").exists())                    # only on that PC
            pc[0] = "2"
            device.job(1000, {"stopped": False})                             # linked again by hand, with another STUMF's word that the stick needn't know
            (self.run / "lend/paired.json").write_text(json.dumps({"id": "cd" * 32}))
            device.job(1000, {"linked": True})
            self.assertIn(who, (stick / device.LINK).read_text())
            (self.run / "link").unlink()
            device.at_start()
            self.assertTrue((self.run / "link").exists())
            self.arg = ""                                                    # nobody has said yet whose PC it is: nothing is linked until then
            (self.run / "link").unlink()
            device.at_start()
            self.assertFalse((self.run / "link").exists())
            device.job(1000, {"mode": "guest"})
            self.assertEqual(told, [{"do": "link", "line": f"STUMF link {word} {who}", "by_hand": False}])
            device.job(1000, {"mode": "admin"})                              # and a PC that becomes the owner's shares nothing any more
            self.assertEqual(told[-1], {"do": "leave"})
            full[0] = True
            r = device.job(1000, {"stopped": True})
            self.assertEqual((r["ok"], "may begin again" in r["error"]), (False, True))

    def test_the_desktops_programs_ask_the_admin_helper(self):
        with mock.patch.object(device.os, "geteuid", return_value=1000), mock.patch.object(device.os, "access", return_value=False), mock.patch.object(daemon, "ask", side_effect=lambda job, timeout=0, **d: daemon.JOBS[job](1000, d, [])) as a, mock.patch.object(daemon, "audit"):
            self.assertEqual(device.keep(mode="guest")["mode"], "guest")
            self.assertEqual(a.call_args[0], ("device",))
        with mock.patch.object(device.os, "geteuid", return_value=1000), mock.patch.object(device.os, "access", return_value=False), mock.patch.object(daemon, "ask", return_value={"error": "gone"}), self.assertRaises(Stop):
            device.keep(mode="guest")

    def test_which_desktop(self):
        self.install(whole=True)
        from stumfos import apps
        with mock.patch.object(apps, "find", return_value={"id": "stumf-home"}), mock.patch.object(apps, "start") as s:
            self.assertNotEqual(device.desktop(), "guest")
            device.keep(mode="admin")
            device.desktop()
            device.desktop()
            self.assertEqual(s.call_count, 1)                                # the window that connects it, once each time
            device.keep(mode="guest")
            self.assertEqual(device.desktop(), "guest")

    def test_what_the_service_looks_for(self):
        """stumf-first.service asks with grep, so the file has to look the way that expects."""
        import re
        import subprocess
        u = (Path(__file__).resolve().parents[1] / "image/overlay/usr/lib/systemd/user/stumf-first.service").read_text()
        cmd = re.search(r'ExecCondition=/bin/sh -c "(.*)"', u)[1].replace("/var/lib/stumf-os", str(self.var)).replace("/run/stumf-os", str(self.run))
        look = lambda: subprocess.run(["/bin/sh", "-c", cmd]).returncode          # noqa: E731
        self.assertEqual(look(), 0)
        device.keep(mode="guest")
        self.assertEqual(look(), 0)
        device.keep(said="2026-12-29 17:05")
        self.assertEqual(look(), 1)


if __name__ == "__main__":
    unittest.main()
