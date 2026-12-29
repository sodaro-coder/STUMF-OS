"""STUMF OS from a USB stick: a throwaway account, nothing on the PC's own drives, and a hardware report.

Two promises, kept in code:
  * the PC's own drives are never written to: at start every drive that isn't the stick is set read-only in the kernel, and nothing
    mounts them by itself. Only the owner's own "install" or "repair" step, typed with its confirmation, lifts that for one drive.
  * this is never a second STUMF on his live data: the stick has its own empty data folder and its own Tailscale name, or none."""
from __future__ import annotations

import json
import os
import re
import time
import shutil
import tempfile
import urllib.request
import zipfile
import zlib
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Iterator, List

from .common import INSTALL, RUN, Stop, must, note, read_json, run, write_json, write_text

USER = "stumf"
WHY = RUN / "live-v3.json"                       # why STUMF himself isn't loaded, for the plain desktop
STICK = Path("/run/initramfs/live")              # where the startup files left the stick mounted, read-only


def released() -> bool:
    """Did this very system pass every install test? The mark is put on the stick after them (image/seal.sh); a build for trying has none."""
    r = read_json(STICK / "LiveOS/released.json", {})
    here = read_json("/usr/lib/stumf-os/deployment.json", {}) or {}
    return bool(isinstance(r, dict) and r.get("version") and r["version"] == here.get("version"))


def is_live() -> bool:
    try:
        return "rd.live.image" in Path("/proc/cmdline").read_text()
    except OSError:
        return False


def drives() -> List[Dict[str, Any]]:
    r = run("lsblk", "-J", "-b", "-o", "NAME,PATH,SIZE,TYPE,TRAN,RM,RO,MODEL,LABEL,FSTYPE,UUID,MOUNTPOINTS")
    try:
        return json.loads(r.stdout)["blockdevices"]
    except (ValueError, KeyError):
        return []


def _names(d: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [d] + [x for c in d.get("children") or [] for x in _names(c)]


def _disks_under(dev: str) -> List[str]:
    """The whole drives a device stands on, through partitions and mapped devices (Ventoy maps its image file)."""
    out: List[str] = []

    def down(p: Path) -> None:
        sl = sorted((p / "slaves").iterdir()) if (p / "slaves").is_dir() else []
        for x in sl:
            down(x.resolve())
        if not sl:
            d = p.parent if (p / "partition").exists() else p
            if f"/dev/{d.name}" not in out:
                out.append(f"/dev/{d.name}")
    try:
        n = os.stat(dev).st_rdev
        down(Path(f"/sys/dev/block/{os.major(n)}:{os.minor(n)}").resolve())
    except OSError:
        pass
    return out


def stick_drive() -> str:
    """The drive this system started from: asked from the kernel, not guessed from a name."""
    src = run("findmnt", "-n", "-o", "SOURCE", STICK).stdout.strip() if STICK.is_dir() else ""
    got = _disks_under(src) if src.startswith("/dev/") else []
    if got:
        return got[0]
    for d in drives():
        if any((x.get("label") or "").startswith("STUMF") for x in _names(d)):
            return d["path"]
    return ""


def is_stick(d: Dict[str, Any]) -> bool:
    """A drive nothing may ever be installed on or wiped: the one we started from, any Ventoy stick, any stick made for STUMF OS."""
    return d["path"] == stick_drive() or any((x.get("label") or "") in ("Ventoy", "VTOYEFI") or (x.get("label") or "").startswith("STUMF") for x in _names(d))


def by_ventoy() -> bool:
    """Ventoy gives its image file to the system as a mapped device with its own name, whatever path it was mounted by."""
    try:
        n = os.stat(STICK).st_dev
        return Path(f"/sys/dev/block/{os.major(n)}:{os.minor(n)}/dm/name").read_text().startswith("ventoy")
    except OSError:
        return False


@contextmanager
def stick_files(write: bool = False) -> Iterator[Path]:
    """The part of the stick Windows shows. A stick with our files copied onto it: the same place, opened for writing only for this moment.
    A Ventoy stick: its big data part, where the image files lie. The kernel holds that one, so it's reached through a second mapping."""
    if not by_ventoy():
        if write:
            must("mount", "-o", "remount,rw", STICK, why="The stick can't be written to")
        try:
            yield STICK
        finally:
            if write:
                os.sync()
                run("mount", "-o", "remount,ro", STICK)
        return
    me = next((d for d in drives() if d["path"] == stick_drive()), {})
    part = next((x for x in _names(me) if x.get("label") == "Ventoy"), None) or max((x for x in _names(me) if x.get("fstype") in ("exfat", "ntfs", "vfat", "ext4")), key=lambda x: int(x.get("size") or 0), default=None)
    if not part:
        raise Stop("The stick's own files can't be reached.")
    at, name = RUN / "stick", "stumf-stick"
    at.mkdir(parents=True, exist_ok=True)
    must("dmsetup", "create", name, *([] if write else ["--readonly"]), "--table", f"0 {int(part['size']) // 512} linear {part['path']} 0", why="The stick's own files can't be reached")
    try:
        fs = {"ntfs": "ntfs3"}.get(part.get("fstype") or "", part.get("fstype") or "exfat")
        must("mount", "-t", fs, "-o", "rw" if write else "ro", f"/dev/mapper/{name}", at, why="The stick's own files can't be opened")
        try:
            yield at
        finally:
            os.sync()
            run("umount", at)
    finally:
        run("dmsetup", "remove", "--retry", name)


def write_to_stick(name: str, text: str) -> bool:
    """A report Windows can read afterwards. One new small file; nothing else on the stick is changed."""
    try:
        with stick_files(True) as d:
            with open(d / name, "w", encoding="utf-8", newline="") as f:
                f.write(text)
                f.flush()
                os.fsync(f.fileno())
        return True
    except (OSError, Stop):
        return False


def whole() -> str:
    """'' when every file of the system on the stick is as it was built. A bad copy or a worn stick is found here, before anything is installed."""
    want = STICK / "SHA256SUMS"
    r = run("sha256sum", "--quiet", "-c", want, cwd=STICK, timeout=1800) if want.is_file() else None
    if r is None:
        return "The stick has no list of fingerprints."
    bad = [ln.split(":")[0].lstrip("./") for ln in r.stdout.splitlines() if "FAILED" in ln]
    return "" if not r.returncode else "Damaged on the stick: " + (", ".join(bad[:4]) or r.stderr.strip()[-200:])


def protect_drives() -> List[str]:
    """Every drive but the stick becomes read-only until the PC restarts."""
    done = []
    for d in drives():
        if d.get("type") != "disk" or is_stick(d) or re.match(r"/dev/(zram|loop|sr|ram)", d["path"]):
            continue
        for x in reversed(_names(d)):
            run("blockdev", "--setro", x["path"])
        done.append(d["path"])
    return done


def _room(app: Path, need: int, name: str) -> None:
    free = shutil.disk_usage(app).free
    if free < need + 50_000_000:
        raise Stop(f"{name} needs {need // 1_000_000} MB unpacked, and there is room for {free // 1_000_000} MB.")


def unpack(pack: Path, app: Path, inner: bool = False) -> None:
    """STUMF V3 out of a zip, a tar or a plain folder into `app`/STUMF.v2, however deep he lies in it (people zip a folder in a folder).
    Says why when it can't."""
    app.mkdir(parents=True, exist_ok=True)
    to, n = app / "STUMF.v2", pack.name
    with tempfile.TemporaryDirectory(dir=app) as t:
        if pack.is_dir():
            _room(app, sum(f.stat().st_size for f in pack.rglob("*") if f.is_file()), n)
            shutil.copytree(pack, Path(t) / "x", symlinks=True)
            got = Path(t) / "x"
        elif pack.suffix.lower() != ".zip":
            if run("tar", "-C", t, "--no-same-owner", "-xf", pack, timeout=600).returncode or not (Path(t) / "STUMF.v2/stumf.py").exists():
                raise Stop(f"{n} isn't STUMF V3, or it's damaged.")
            got = Path(t) / "STUMF.v2"
        else:
            try:
                with zipfile.ZipFile(pack) as z:
                    names = set(z.namelist())
                    if any(x.endswith("stumfos/live.py") for x in names):
                        raise Stop(f"{n} is STUMF OS's own code. STUMF himself is the other one: STUMF.v2.")
                    tops = sorted((x[:-len("stumf.py")] for x in names if (x == "stumf.py" or x.endswith("/stumf.py")) and x[:-len("stumf.py")] + "launcher.py" in names), key=lambda x: (x.count("/"), x))
                    if not tops:
                        more = [x for x in names if x.lower().endswith(".zip") and "stumf" in x.lower()]
                        if inner or not more:
                            raise Stop(f"{n} is a zip, but STUMF V3 isn't in it.")
                        unpack(Path(z.extract(sorted(more)[0], t)), app, True)
                        return
                    take = [x for x in z.infolist() if x.filename.startswith(tops[0])]
                    _room(app, sum(x.file_size for x in take), n)
                    z.extractall(Path(t) / "x", take)              # zipfile keeps every name inside the folder it's given
                    got = Path(t) / "x" / tops[0]
            except (zipfile.BadZipFile, zlib.error, EOFError):
                raise Stop(f"{n} is damaged or didn't copy completely. Download it and copy it again.") from None
            except (OSError, RuntimeError, NotImplementedError, ValueError) as e:
                raise Stop(f"{n} can't be unpacked: {getattr(e, 'strerror', None) or e}.") from None
        if to.exists():
            shutil.rmtree(to)
        shutil.move(str(got), to)


def packs(at: Path) -> List[Path]:
    """Everything under `at` that may be STUMF V3, the likeliest and newest first: zips and his unzipped folder, at the top or up to two folders down."""
    out: List[Path] = []

    def look(d: Path, deep: int) -> None:
        try:
            inside = sorted(d.iterdir())
        except OSError:
            return
        if (d / "stumf.py").is_file() and (d / "launcher.py").is_file():
            out.append(d)
            return
        out.extend(x for x in inside if x.is_file() and not x.name.startswith("._") and (x.suffix.lower() == ".zip" or (x.name.startswith("stumf-v3") and x.name.endswith(".tar.zst"))))
        for x in inside if deep else []:
            if x.is_dir() and not x.is_symlink() and not x.name.startswith((".", "$", "System Volume")):
                look(x, deep - 1)
    look(at, 2)

    def age(x: Path) -> float:                 # the newest download first, when an older one is still there
        try:
            return -x.stat().st_mtime
        except OSError:
            return 0.0
    return sorted(out, key=lambda x: (0 if "stumf" in x.name.lower() else 1, len(x.parts), age(x), x.name))


def bring(app: Path) -> str:
    """Puts STUMF V3 in place from the stick, or from what was downloaded in this session. '' when he's there, else the reason in plain words."""
    whys: List[str] = []

    def one(at: Path) -> bool:
        for p in packs(at)[:12]:
            try:
                unpack(p, app)
                return True
            except Stop as e:
                if "stumf" in p.name.lower() or len(whys) < 2:
                    whys.append(str(e))
        return False
    seen = ""
    try:
        with stick_files() as at:
            if one(at):
                return ""
            seen = ", ".join(sorted(x.name for x in at.iterdir() if not x.name.startswith((".", "$", "System Volume")))[:8])
    except (Stop, OSError) as e:
        whys.append(f"The stick's own files can't be read ({e}).")
    if one(app.parent / "Downloads"):
        return ""
    pre = Path("/usr/share/stumf-os/stumf-v3.tar.zst")
    if pre.is_file():
        try:
            unpack(pre, app)
            return ""
        except Stop as e:
            whys.append(str(e))
    if whys:
        return " ".join(whys[:2])
    return "STUMF V3's zip isn't on the stick." + (f" On it: {seen}." if seen else "")


def zone(v3: Path) -> str:
    """The clock shows the owner's own time: a stick can't know where it is, but his STUMF names his time zone."""
    for f in ("sodaro/util.py", "town.py", "stumf.py"):
        try:
            m = re.search(r"""["']((?:America|Europe|Asia|Africa|Australia|Pacific|Atlantic)/[A-Za-z_]+(?:/[A-Za-z_]+)?)["']""", (v3 / f).read_text(errors="replace"))
        except OSError:
            continue
        if m and (Path("/usr/share/zoneinfo") / m[1]).is_file():
            run("ln", "-sfn", f"../usr/share/zoneinfo/{m[1]}", "/etc/localtime")
            return m[1]
    return ""


def network_zone() -> str:
    """Where the network says this is: the same service Fedora's own installer asks. '' without an answer."""
    try:
        with urllib.request.urlopen("https://geoip.fedoraproject.org/city", timeout=6) as r:
            z = str(json.load(r).get("time_zone") or "")
    except (OSError, ValueError):
        return ""
    return z if re.fullmatch(r"[A-Za-z_]+(/[A-Za-z_+-]+){1,2}", z) and (Path("/usr/share/zoneinfo") / z).is_file() else ""


def beside_windows() -> bool:
    """Is Windows on this PC? It keeps the PC's own clock in local time."""
    return any((x.get("fstype") or "") in ("ntfs", "BitLocker") for d in drives() if not is_stick(d) for x in _names(d))


def clock() -> None:
    """The PC's clock is only read, never set, so whatever is installed on the PC keeps its time. With Windows on it, it shows local time."""
    f = Path("/etc/chrony.conf")
    if f.is_file():
        write_text(f, re.sub(r"(?m)^(rtcsync|rtcfile|hwclockfile)", r"#\1", f.read_text()))
    run("udevadm", "settle", "-t", "10")            # what is on a drive is only known once udev has looked at it
    if beside_windows():
        write_text("/etc/adjtime", "0.0 0 0.0\n0\nLOCAL\n")
        try:
            t = local_clock(int(Path("/sys/class/rtc/rtc0/since_epoch").read_text()), time.time())
            if t:
                time.clock_settime(time.CLOCK_REALTIME, t)
            note("live", "Windows is on this PC, so its clock was read as local time.", True, "Set right." if t else "It was right already.")
        except (OSError, ValueError) as e:
            note("live", "The PC's clock couldn't be read as local time.", False, str(e))


def local_clock(shown: int, now: float) -> float:
    """What time it really is when the PC's clock (`shown`, as if it were world time) shows local time; 0 when the system doesn't go by it."""
    time.tzset()                                      # the zone was set a moment ago, in this same run
    if abs(now - shown) > 120:
        return 0.0
    return time.mktime((*time.gmtime(shown)[:6], 0, 0, -1)) + (now - shown)


def place(home: Path) -> str:
    from . import device
    if device.state()["mode"] == "guest":           # somebody else's PC: nothing of the owner's goes onto it, not even for one evening
        z = ""
        try:
            with stick_files() as at:
                z = next((p.name for p in packs(at) if "stumf" in p.name.lower()), "")
        except (Stop, OSError):
            pass
        write_json(WHY, {"why": "", "left": z})
        note("live", "This PC is somebody else's, so STUMF isn't loaded.", True, f"{z} on the stick was left alone." if z else "")
        return "This PC is somebody else's, so STUMF isn't loaded."
    app = home / "stumf"
    try:
        why = bring(app)
    except OSError as e:
        why = f"STUMF V3 couldn't be put in place: {e.strerror or e}."
    write_json(WHY, {"why": why})
    if why:
        note("live", "STUMF V3 isn't loaded.", False, why)
        return why
    write_json(INSTALL, {"user": USER, "uid": 1000, "live": True, "v3": True, "v3_dir": str(app / "STUMF.v2"), "zone": zone(app / "STUMF.v2")})
    write_text(home / ".config/systemd/user/stumf.service", UNIT)
    w = home / ".config/systemd/user/default.target.wants"
    w.mkdir(parents=True, exist_ok=True)
    if not (w / "stumf.service").is_symlink():
        (w / "stumf.service").symlink_to("../stumf.service")
    return ""


def find_zone() -> int:
    """Once the network is there, and only when nothing named his time zone yet: on the stick his STUMF's zip can, on an installed laptop the install or he
    himself. No answer is a failure, so that it's asked again: the Wi-Fi is often joined long after the start (2026-12-27: his laptop stood on world time)."""
    if (read_json(INSTALL, {}) or {}).get("zone"):
        return 0
    now = os.path.realpath("/etc/localtime").split("/zoneinfo/", 1)[-1]
    z = now if not is_live() and now not in ("UTC", "Etc/UTC", "Universal", "/etc/localtime") else network_zone()
    if not z:
        return 1
    if z != now:
        run("timedatectl", "set-timezone", z)
        note("live", f"The clock shows the time of {z.split('/')[-1].replace('_', ' ')}.", True)
    write_json(INSTALL, {**(read_json(INSTALL, {}) or {}), "zone": z})      # once: a zone he picks later stays, world time too
    return 0


def load() -> str:
    """The plain desktop's "Load STUMF" button: looks again, for a zip that was put there or downloaded since the start."""
    from . import health
    if not is_live():
        raise Stop("This is only for STUMF OS running from a USB stick.")
    home = Path("/home") / USER
    if (read_json(INSTALL, {}) or {}).get("v3"):
        return ""
    why = place(home)
    if not why:
        for x in (home / "stumf", home / ".config"):
            run("chown", "-R", f"{USER}:{USER}", x)
            run("restorecon", "-RF", x)
        health.as_owner("systemctl", "--user", "daemon-reload")
        health.as_owner("systemctl", "--user", "--no-block", "start", "stumf")
        health.as_owner("systemctl", "--user", "reset-failed", "stumf-desktop.service")
        health.as_owner("systemctl", "--user", "--no-block", "start", "stumf-desktop.service")
    return why


def setup() -> int:
    locked = protect_drives()
    # what is new since the start is kept in memory: a fifth of it is the usual limit, too little for his STUMF and an app on a small PC (it swaps out, squeezed)
    run("mount", "-o", "remount,size=60%,nr_inodes=1m", "/run")
    if run("id", USER).returncode:
        must("useradd", "-m", "-u", "1000", "-G", "systemd-journal,wheel,video,audio,input,render,stumf-owner", "-s", "/bin/bash", USER, why="The stick's account couldn't be made")
        run("passwd", "-d", USER)
    # logs stay in memory: the stick's layer for changes can't be watched, so nobody could read them there
    write_text("/run/systemd/journald.conf.d/stick.conf", "[Journal]\nStorage=volatile\nRuntimeMaxUse=32M\n")
    run("systemctl", "--no-block", "restart", "systemd-journald")
    home = Path("/home") / USER
    write_json(INSTALL, {"user": USER, "uid": 1000, "live": True, "v3": False})
    from . import device
    device.at_start()
    # STUMF himself may be on the stick, beside the system: the zip that GitHub's own Download button makes, copied over as it is
    place(home)
    clock()
    run("chown", "-R", f"{USER}:{USER}", home)
    run("restorecon", "-RF", home)
    write_text("/etc/greetd/config.toml", f'[general]\nsource_profile = false\n[terminal]\nvt = 1\n[default_session]\ncommand = "/usr/lib/stumf-os/session/greeter"\nuser = "greetd"\n'
               f'[initial_session]\ncommand = "/usr/lib/stumf-os/session/start"\nuser = "{USER}"\n')
    Path("/var/lib/systemd/linger").mkdir(parents=True, exist_ok=True)
    (Path("/var/lib/systemd/linger") / USER).touch()
    note("live", "Started from a USB stick.", True, "Drives set to read-only: " + (", ".join(locked) or "none found"))
    return 0


UNIT = """[Unit]
Description=STUMF
After=network-online.target
[Service]
WorkingDirectory=%h/stumf/STUMF.v2
ExecStart=/usr/bin/python3 launcher.py --no-browser
Restart=always
RestartSec=5
MemoryMax=80%
CPUWeight=300
[Install]
WantedBy=default.target
"""


def unlock(path: str) -> None:
    """For the owner's own install or repair step only: writing to one named drive is allowed again."""
    for d in drives():
        if d["path"] == path:
            for x in _names(d):
                run("blockdev", "--setrw", x["path"])
            return
    raise Stop(f"There is no drive {path}.")


def pc() -> List[Dict[str, Any]]:
    """STUMF OS on the drives of the PC the stick is in. Only looks: every drive is still read-only."""
    from . import boot
    out, at = [], RUN / "look"
    at.mkdir(parents=True, exist_ok=True)
    for d in drives():
        for x in _names(d) if not is_stick(d) else []:
            if x.get("fstype") != "btrfs" or run("mount", "-o", "ro,subvolid=5,rescue=nologreplay", x["path"], at).returncode:
                continue
            try:
                top = boot.Disk(at, at, x.get("uuid") or "")
                i = next((i for i in (read_json(top.path(v) / "etc/stumf-os/install.json") for v in reversed(top.systems())) if i and i.get("btrfs_uuid") == x.get("uuid")), None)
                if i:
                    out.append({**i, "drive": d["path"], "model": (d.get("model") or "").strip(), "systems": top.systems()})
            finally:
                run("umount", at)
    return out


def repair(a: List[str] = ()) -> int:
    """From the stick: put STUMF OS back on the PC's startup menu, or make an earlier version the one that starts. Asks first, then unlocks
    that one drive."""
    from . import boot
    if not is_live():
        raise Stop("This is for the USB stick. On the installed system use the startup menu's repair mode.")
    found = pc()
    if not found:
        raise Stop("There's no STUMF OS on this PC's own drive, or the drive can't be read.")
    i = found[0]
    good = [v for v in reversed(i["systems"])]
    print(f"STUMF OS is on {i['model'] or i['drive']}: " + ", ".join(good))
    print("This writes three small files in Fedora's startup folder. Fedora, STUMF and your files aren't changed.")
    v = input("Version to start (Enter: the last one that worked): ").strip()
    if input("Type YES to do it: ").strip() != "YES":
        print("Nothing was changed.")
        return 1
    unlock(i["drive"])
    boot.PC.clear()
    boot.PC.update(i)
    with boot.disk() as d:
        e, st = d.env(), d.state()["systems"]
        worked = [x for x in d.systems() if (st.get(x) or {}).get("state") == "good"]
        v = v or (e.get("stumf_good", "") if e.get("stumf_good") in d.systems() else "") or (worked[-1] if worked else "")
        if v not in d.systems():
            raise Stop(f"{v or 'A version that worked'} isn't on the drive.")
        d.go_back(v)
        d.add_line()
    note("repair", f"The startup menu starts STUMF OS {v} again.", True)
    print(f"Done. Take the stick out and restart: STUMF OS {v} is on the startup menu.")
    return 0
