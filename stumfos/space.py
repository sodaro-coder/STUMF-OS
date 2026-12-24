"""Room on the drive: what is on it that STUMF doesn't use, what would come back, and taking it away once the owner has confirmed it.

Three steps, and only the last one removes anything:
  look()     what can go and what stays, with sizes. It only reads.
  confirm()  writes the owner's choice down: the exact list of files as they were when he saw it, and the systems he ticked
  go()       does it, one phase at a time, and remembers the phase. After a power cut it goes on where it was

What holds, whatever the list says:
  * before the first delete every file STUMF needs is read to its end and opened, copied to a second place on the drive (a copy that shares
    its blocks, so it takes no room), and both are compared. If anything is wrong nothing is removed
  * a file goes only if it's still the one he saw: same place, same size, same time, and nothing of STUMF names it by now
  * the system that runs, its earlier versions, the startup parts, the home folder and any USB stick are never on the list
  * no partition is moved. A system that is a folder in the same file system just goes; one with its own partition is joined to ours
  * STUMF, an update and the phone can't start it: it needs the owner's password for this PC, typed there"""
from __future__ import annotations

import gzip
import json
import os
import re
import secrets
import shutil
import stat
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, Iterator, List, Optional, Tuple

from . import boot, keep
from .common import INSTALL, RUN, VAR, Stop, must, note, only_one, read_json, run, write_json, write_text

STATE = VAR / "space.json"              # where go() is
LOOK = VAR / "space-look.json"          # what the owner was shown
LISTS = VAR / "space"                   # the exact files, one list per confirmation
STARTS, HOURS = 3, 24                   # STUMF OS has to have proven itself on this PC before the buttons work
ESP, BIOS, MSR, WINRE = "c12a7328-f81f-11d2-ba4b-00a0c93ec93b", "21686148-6449-6e6f-744e-656564454649", "e3c9e316-0b5c-4db8-817d-f92df00215ae", "de94bba4-06d1-4d40-a16a-bfd50179d6ac"
CLOSED = ("crypto_LUKS", "LVM2_member", "BitLocker", "zfs_member", "linux_raid_member")     # may hold a system that can't be seen from outside
PHASES = ("check", "copy", "stand", "files", "copies", "systems", "parts", "startup", "proof")
SAY = {"check": "Reading and opening everything STUMF needs.", "copy": "Making a second copy of it and comparing the two.", "stand": "Making STUMF OS stand on its own.",
       "files": "Removing the files STUMF doesn't use.", "copies": "Removing old copies of the home folder.", "systems": "Removing the other systems.", "parts": "Adding their room to STUMF OS.",
       "startup": "Cleaning up the startup menu.", "proof": "Comparing STUMF's things with how they were before."}


def _install() -> Dict[str, Any]:
    return boot.PC or read_json(INSTALL, {}) or {}


# ---- what else is on the drive ---------------------------------------------------------------------------------------------------------------------
def _os_name(p: Path) -> str:
    for f in ("usr/lib/os-release", "etc/os-release"):
        try:
            m = re.search(r'^PRETTY_NAME="?([^"\n]+)', (p / f).read_text(errors="replace"), re.M)
            if m and not (p / f).is_symlink():
                return m.group(1).strip()
        except OSError:
            pass
    return "Windows" if any((p / x).is_dir() for x in ("Windows/System32", "WINDOWS/system32")) else ""


def folders(top: Path, i: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Systems, home folders and old copies that are folders (subvolumes) in our own file system."""
    mine = i["home_subvol"].strip("/")
    out = []
    names = [ln.split(" path ", 1)[1] for ln in must("btrfs", "subvolume", "list", top, why="The drive's folders couldn't be listed").splitlines() if " path " in ln]
    systems = {n: _os_name(top / n) for n in names}
    for n in sorted(names):
        if n == mine or n.startswith((mine + "/", "stumfos/")) or n == "stumfos" or any(n.startswith(x["path"] + "/") for x in out):
            continue
        p = top / n
        ro = run("btrfs", "property", "get", "-ts", p, "ro").stdout.strip() == "ro=true"
        os_ = systems[n]
        homes = [x for x in os.listdir(p) if (p / x).is_dir() and not (p / x).is_symlink() and any((p / x / y).exists() for y in (".bashrc", ".config", ".profile"))] if not os_ else []
        x: Dict[str, Any] = {"path": n, "id": "folder:" + n, "size": keep._size(p), "pick": True}
        if os_ and ro:
            x.update(kind="copy", name=f"An old copy of {os_}")
        elif os_:
            x.update(kind="system", name=os_)
        elif homes:
            s = any((p / h / ".stumf").exists() for h in homes)
            x.update(kind="home", name=("An old copy of the home folder" if ro else "The home folder of another system") + f" ({', '.join(sorted(homes)[:3])})", pick=not s, **({"note": "There's STUMF data in it, so it stays unless you tick it."} if s else {}))
        elif {"lib", "log"} <= set(os.listdir(p)):
            x.update(kind="part", name="Working files of another system")
        elif x["size"] < 1 << 20:
            x.update(kind="part", name=f"An empty part ({n})")
        else:
            x.update(kind="unknown", name=f"Something else ({n})", pick=False, note="STUMF OS doesn't know what it is, so it stays unless you tick it.")
        out.append(x)
    return out


def _flat(d: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [d] + [x for c in d.get("children") or [] for x in _flat(c)]


def blocks() -> List[Dict[str, Any]]:
    r = run("lsblk", "-J", "-b", "-o", "NAME,PATH,SIZE,START,TYPE,TRAN,RM,MODEL,LABEL,FSTYPE,UUID,PARTUUID,PARTTYPE,PARTN,PKNAME,MOUNTPOINTS")
    try:
        L = json.loads(r.stdout)["blockdevices"]
    except (ValueError, KeyError):
        return []
    for x in (x for d in L for x in _flat(d) if x.get("type") == "part" and not x.get("fstype")):          # asked from the part itself, not only from what was noted about it
        t = dict(ln.split("=", 1) for ln in run("blkid", "-p", "-o", "export", x["path"]).stdout.splitlines() if "=" in ln)
        x.update({a: x.get(a) or t.get(b) for a, b in (("fstype", "TYPE"), ("uuid", "UUID"), ("label", "LABEL"), ("partuuid", "PART_ENTRY_UUID"), ("parttype", "PART_ENTRY_TYPE"))})
    return L


def parts(i: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """(partitions on STUMF OS's own drive that hold something else, systems on other drives: only told, never offered)."""
    here, there = [], []
    at = RUN / "look"
    at.mkdir(parents=True, exist_ok=True)
    for d in blocks():
        L = [x for x in _flat(d) if x is not d]
        ours = any((x.get("uuid") or "") == i["btrfs_uuid"] for x in _flat(d))
        for x in L:
            t = (x.get("parttype") or "").lower()
            if x.get("type") != "part" or (x.get("uuid") or "") in (i["btrfs_uuid"], i.get("boot_uuid") or "-") or t in (ESP, BIOS, "0xef") or x.get("children") or any(x.get("mountpoints") or []):
                continue
            fs, os_, starts, opened = x.get("fstype") or "", "", False, False
            if fs == "swap":
                continue
            opt = {"btrfs": "ro,rescue=nologreplay", "ext4": "ro,noload", "ext3": "ro,noload", "xfs": "ro,norecovery", "ntfs": "ro"}.get(fs)
            has = False
            if opt and run("mount", "-t", "ntfs3" if fs == "ntfs" else fs, "-o", opt, x["path"], at).returncode == 0:
                opened = True
                try:
                    os_ = _os_name(at) or next((n for n in map(_os_name, sorted(p for p in at.iterdir() if p.is_dir())) if n), "") if os.access(at, os.R_OK) else ""
                    starts = any((at / n).is_dir() for n in ("grub2", "grub", "loader")) and not os_
                    has = any(p.name not in ("lost+found", "System Volume Information", "$RECYCLE.BIN") for p in at.iterdir())
                finally:
                    run("umount", at)
            y = {"id": "part:" + (x.get("partuuid") or x["path"]), "path": x["path"], "partuuid": x.get("partuuid") or "", "size": int(x["size"]), "fs": fs, "pick": True}
            if os_:
                y.update(kind="system", name=os_)
            elif t in (MSR, WINRE):
                y.update(kind="part", name="Windows' own small part")
            elif opened and not has:
                y.update(kind="part", name="An empty part")
            elif starts and int(x["size"]) <= 3 << 30:
                y.update(kind="part", name="Startup files of another system")
            else:
                y.update(kind="unknown", pick=False, name=f"Something else ({x.get('label') or fs or 'no name'})", note="STUMF OS can't tell what is on it, so it stays unless you tick it.")
            if ours:
                here.append(y)
            elif os_ and d.get("tran") != "usb":
                there.append({**y, "drive": (d.get("model") or d["path"]).strip()})
    return here, there


# ---- may the buttons work yet? --------------------------------------------------------------------------------------------------------------------
def gate(i: Optional[Dict[str, Any]] = None, now: Optional[float] = None) -> str:
    """'' when removing may be offered, else the plain reason it isn't yet."""
    i = i if i is not None else _install()
    if i.get("live"):
        return "This is the USB stick. It can only do this together with installing."
    if not boot.running() or not i.get("btrfs_uuid"):
        return "This works on an installed STUMF OS only."
    lab = Path("/dev/disk/by-label/LABTEST").exists()
    if run("systemd-detect-virt", "--vm", "--quiet").returncode == 0 and not lab:
        return "This is a virtual machine, not your PC."
    s = read_json(VAR / "starts.json", {}) or {}
    good, first = int(s.get("good") or 0), float(s.get("first") or 0)
    hours = ((now or time.time()) - first) / 3600 if first else 0
    if not lab and (good < STARTS or hours < HOURS):
        return f"STUMF OS has to prove itself on this PC first: {min(good, STARTS)} of {STARTS} good starts and {min(int(hours), HOURS)} of {HOURS} hours so far. Until then the old system is your way back."
    with boot.disk() as d:
        if d.env().get("stumf_try"):
            return "A new STUMF OS version is still being tried. Do this after it's proven."
    return ""


def count_start(ok: bool) -> None:
    """Called by the health check at every start."""
    f = VAR / "starts.json"
    s = read_json(f, {}) or {}
    if ok:
        s["good"] = int(s.get("good") or 0) + 1
        s.setdefault("first", int(time.time()))
    s["last"] = {"t": int(time.time()), "ok": ok}
    write_json(f, s)


# ---- the list -------------------------------------------------------------------------------------------------------------------------------------------
def home_now(i: Dict[str, Any]) -> Tuple[Path, str]:
    """(where his home folder is right now, how STUMF knows it)."""
    h = i.get("home_path") or f"{i['home_target'].rstrip('/')}/{i['user']}"
    return Path(i.get("home_at") or h), h


def old_root(top: Path, i: Dict[str, Any]) -> Path:
    r = (i.get("root_subvol") or "").strip("/")
    return top / r if r and (top / r / "etc").is_dir() else Path("/nonexistent")


def look(extra: Iterable[str] = (), say: Callable[[str], None] = lambda t: None) -> Dict[str, Any]:
    i = _install()
    with boot.disk(look=True) as d:
        home, as_ = home_now(i)
        k = keep.Keep(home, as_, old_root(d.top, i), extra, say)
        got = k.look()
        say("Looking at the other systems on the drive.")
        sys_ = folders(d.top, i)
        here, there = parts(i)
        undo = d.base / "home-undo"
        copies = len(list(undo.iterdir())) if undo.is_dir() else 0
        u = shutil.disk_usage(d.top)
    out = {"id": time.strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(3), "t": int(time.time()), "home": got, "systems": sys_ + here, "elsewhere": there, "undo_points": copies,
           "free": u.free, "total": u.total, "extra": [str(x) for x in extra], "sign_in_again": sign_ins(home)}
    out["back"] = {"files": sum(x["size"] for x in got["remove"]), "systems": sum(x["size"] for x in out["systems"] if x["pick"])}
    write_json(LOOK, out, 0o600)
    return out


def sign_ins(home: Path) -> List[str]:
    """What is tied to the old system and has to be signed in to again, by name. Everything else moves as files."""
    out = []
    names = [n for n, f in (("Chrome", ".config/google-chrome"), ("Firefox", ".mozilla/firefox"), ("Brave", ".config/BraveSoftware"), ("Edge", ".config/microsoft-edge")) if (home / f).is_dir()]
    if names:
        out.append(f"Websites you're signed in to in {' and '.join(names)}: once more, in STUMF OS's own browser. STUMF's own sign-ins, Google Voice included, move with him.")
    return out


def confirm(look_id: str, files: bool, systems: List[str], accept: Iterable[str] = (), wait: bool = False) -> Dict[str, Any]:
    """The owner's choice, written down exactly as he saw it. `accept` names damaged files he said may stay as they are."""
    lk = read_json(LOOK, {}) or {}
    if not lk or lk.get("id") != look_id or time.time() - lk["t"] > 3600:
        raise Stop("That list is too old. Look again first.")
    if (read_json(STATE, {}) or {}).get("phase") not in (None, "done", "stopped"):
        raise Stop("An earlier clean-up isn't finished yet.")
    known = {x["id"]: x for x in lk["systems"]}
    bad = [x for x in systems if x not in known]
    if bad:
        raise Stop("One of those isn't on the list.")
    home, _ = home_now(_install())
    LISTS.mkdir(parents=True, exist_ok=True, mode=0o700)
    n = 0
    with gzip.open(LISTS / f"{look_id}.gz", "wt", encoding="utf-8") as f:
        for r in lk["home"]["remove"] if files else []:
            for p in keep._walk(home / r["path"]):
                try:
                    st = p.lstat()
                except OSError:
                    continue
                if stat.S_ISREG(st.st_mode) or stat.S_ISLNK(st.st_mode):
                    f.write(json.dumps([os.fspath(p.relative_to(home)).encode("utf-8", "surrogateescape").decode("latin-1"), st.st_size, st.st_mtime_ns]) + "\n")
                    n += 1
    os.chmod(LISTS / f"{look_id}.gz", 0o600)
    s = {"id": look_id, "phase": "wait" if wait else PHASES[0], "files": files, "count": n, "systems": [known[x] for x in systems], "accept": sorted(accept), "extra": lk["extra"], "t": int(time.time()), "free_before": lk["free"]}
    write_json(STATE, s, 0o600)
    return s


# ---- doing it ------------------------------------------------------------------------------------------------------------------------------------------
class Work:
    def __init__(self, d: "boot.Disk", s: Dict[str, Any], say: Callable[[str], None]):
        self.d, self.s, self.say, self.i = d, s, say, _install()
        self.home, self.as_ = home_now(self.i)
        self.at = d.base / "keep" / s["id"]
        self.sums = self.at / "sums.json"

    def step(self, phase: str, **more: Any) -> None:
        self.s.update(phase=phase, **more)
        write_json(STATE, self.s, 0o600)
        os.sync()

    # 1 -- nothing is written before this has passed
    def needed(self) -> List[str]:
        """The files that have to come through whole: STUMF's data and code settings, and every document he uses."""
        k = keep.Keep(self.home, self.as_, old_root(self.d.top, self.i), self.s.get("extra") or ())
        got = k.look()
        self.fresh = got
        L = [x for x in sorted(os.listdir(self.home)) if x.startswith(".stumf")] + [x["path"] for x in got["used"]] + [x["path"] for x in got["unsure"]]
        L += [x for x in (".config/systemd/user", ".config/stumf-os", ".config/rclone", ".config/gh", ".ssh", ".gnupg", ".gitconfig", ".git-credentials", ".netrc", ".local/share/keyrings", ".config/environment.d") if (self.home / x).exists()]
        out: Dict[str, None] = {}
        for r in L:
            for p in keep._walk(self.home / r):
                try:
                    if p.is_symlink() or stat.S_ISREG(p.lstat().st_mode):
                        out[str(p.relative_to(self.home))] = None
                except OSError:
                    out[str(p.relative_to(self.home))] = None
        return list(out)

    def check(self) -> None:
        self.files = self.needed()
        bad = []
        for r in self.files:
            p = self.home / r
            why = "" if p.is_symlink() else keep.opens(p)
            if why and r not in self.s["accept"] and not (why in ("it's empty", "its text is broken") and not r.startswith(".stumf")) and not (
                    why == "it's empty" and r not in (".stumf/config.json", ".stumf/secret.key")):         # empty before the install too: carry.py compares what had something in it
                bad.append({"path": r, "why": why, "copy": str(keep.good_copy(self.home, r, self._undo()) or "")})
        if bad:
            self.step("stopped", why="damaged", damaged=bad)
            raise Stop(f"{len(bad)} of STUMF's files can't be trusted, so nothing was removed: " + "; ".join(f"{x['path']} ({x['why']})" for x in bad[:4]))

    def _undo(self) -> List[Path]:
        u = self.d.base / "home-undo"
        rel = os.path.relpath(self.as_, self.i["home_target"])
        return [x / rel for x in sorted(u.iterdir(), reverse=True)] if u.is_dir() else []

    # 2
    def copy(self) -> None:
        files = getattr(self, "files", None) or self.needed()
        if not self.at.exists():
            (self.d.base / "keep").mkdir(mode=0o700, parents=True, exist_ok=True)
            must("btrfs", "subvolume", "create", self.at, why="There's no room for the second copy, so nothing was removed")
            os.chmod(self.at, 0o700)
        real = self.d.top / self.i["home_subvol"].strip("/") / os.path.relpath(self.as_, self.i["home_target"])     # the same folder through the same mount, so blocks can be shared
        to = self.at / "home"
        sums: Dict[str, str] = {}
        try:
            for r in files:
                a, b = real / r, to / r
                b.parent.mkdir(parents=True, exist_ok=True)
                if os.path.lexists(b):
                    b.unlink()
                if a.is_symlink():
                    os.symlink(os.readlink(a), b)
                else:
                    if run("cp", "--reflink=always", "--preserve=all", a, b).returncode:
                        shutil.copy2(a, b)
                sums[r] = keep.fingerprint(a)
                if keep.fingerprint(b) != sums[r]:
                    raise Stop(f"The second copy of {r} isn't the same as the first, so nothing was removed.")
        except OSError as e:
            shutil.rmtree(to, ignore_errors=True)
            self.step("stopped", why="copy")
            raise Stop(f"The second copy couldn't be made ({e.strerror}), so nothing was removed.") from None
        except Stop:
            self.step("stopped", why="copy")
            raise
        write_json(self.sums, {"files": sums, "counts": keep.counts(self.home)}, 0o600)
        os.sync()

    def main_goes(self) -> bool:
        """Is the Fedora that STUMF OS was installed beside among what he ticked?"""
        r = (self.i.get("root_subvol") or "").strip("/")
        return bool(r) and any(x["id"] == "folder:" + r for x in self.s["systems"])

    def staying(self) -> bool:
        """Does another system stay on this drive? Then the startup menu that lists it stays too."""
        go = {x["id"] for x in self.s["systems"]}
        return any(x["id"] not in go and (x["kind"] == "system" or x.get("fs") in CLOSED) for x in folders(self.d.top, self.i) + parts(self.i)[0])

    # 3
    def stand(self) -> None:
        """STUMF OS needs nothing of the old Fedora any more: Tailscale's name, his files outside the home folder, the startup menu."""
        if not self.main_goes():
            return
        old, var = old_root(self.d.top, self.i), self.d.base / "var"
        ts = self.i.get("tailscale")
        src = self.d.top / (self.i.get("var_subvol") or "").strip("/") / ts if ts else None
        if src is not None and (src / "tailscaled.state").exists():
            live = boot.running() and os.path.ismount("/var/lib/tailscale")
            if live:
                run("systemctl", "stop", "tailscaled")
                run("umount", "/var/lib/tailscale")
            to = var / "lib/tailscale"
            to.mkdir(parents=True, exist_ok=True)
            must("cp", "-a", f"{src}/.", to, why="Tailscale's name couldn't be taken over, so nothing was removed")
            for f in keep._walk(src):
                if f.is_file() and not f.is_symlink() and f.name != "tailscaled.sock" and keep.fingerprint(f) != keep.fingerprint(to / f.relative_to(src)):
                    raise Stop("Tailscale's name wasn't copied whole, so nothing was removed.")
            os.chmod(to, 0o700)
            for v in self.d.systems():
                with writable(self.d.path(v)) as p:
                    f = p / "etc/fstab"
                    write_text(f, "".join(ln for ln in f.read_text().splitlines(True) if " /var/lib/tailscale " not in ln))
            if live:
                run("systemctl", "daemon-reload")
                run("systemctl", "start", "tailscaled")
        got = getattr(self, "fresh", None) or keep.Keep(self.home, self.as_, old, self.s.get("extra") or ()).look()
        self._outside(got["outside"], old)
        for v in self.d.systems():
            with writable(self.d.path(v)) as p:
                f = p / "etc/stumf-os/install.json"
                x = read_json(f, {}) or {}
                x.pop("tailscale", None)
                write_json(f, {**x, "only": True})
        if self.staying():
            self.d.set_env(default="1", next="")
            self.d.write_menu()
        else:
            own_menu(self.d)
        os.sync()

    def _outside(self, L: List[Dict[str, Any]], old: Path) -> None:
        """Files STUMF names outside the home folder: a copy in the home folder, and one at the same place when STUMF OS has nothing there."""
        safe = Path(self.home) / "stumf-from-fedora"
        for x in L:
            a = old / x["path"].lstrip("/")
            if not a.exists() or x["size"] > 20 << 30:
                continue
            b = safe / x["path"].lstrip("/")
            b.parent.mkdir(parents=True, exist_ok=True)
            must("cp", "-a", "--reflink=auto", "--remove-destination", "-T", a, b, why=f"{x['path']} couldn't be copied, so nothing was removed")
            if x["path"].startswith(("/opt/", "/srv/", "/usr/local/", "/data/")) and boot.running() and not os.path.lexists(x["path"]) and not x["path"].startswith("/usr/"):
                Path(x["path"]).parent.mkdir(parents=True, exist_ok=True)
                run("cp", "-a", "--reflink=auto", a, x["path"])
        for ln in (f"var/spool/cron/{self.i['user']}",):
            if (old / ln).is_file():
                (safe / "cron").mkdir(parents=True, exist_ok=True)
                shutil.copy2(old / ln, safe / "cron" / self.i["user"])
        if safe.exists():
            run("chown", "-R", f"{self.i['uid']}:", safe)

    # 4
    def remove_files(self) -> None:
        f = LISTS / f"{self.s['id']}.gz"
        if not self.s["files"] or not f.exists():
            return
        got = getattr(self, "fresh", None) or keep.Keep(self.home, self.as_, old_root(self.d.top, self.i), self.s.get("extra") or ()).look()
        may = {x["path"] for x in got["remove"]}            # what nothing of STUMF names now, not only when he looked
        n = freed = kept = 0
        dirs = set()
        with gzip.open(f, "rt", encoding="utf-8") as o:
            for ln in o:
                r, size, mt = json.loads(ln)
                r = r.encode("latin-1").decode("utf-8", "surrogateescape")
                p = self.home / r
                if not inside(self.home, p) or not keep.Keep._under(r, may):
                    kept += 1
                    continue
                try:
                    st = p.lstat()
                    if (st.st_size, st.st_mtime_ns) != (size, mt):
                        kept += 1
                        continue
                    p.unlink()
                    n, freed = n + 1, freed + st.st_blocks * 512
                    dirs.add(p.parent)
                except FileNotFoundError:
                    dirs.add(p.parent)
                except OSError:
                    kept += 1
        for d in sorted({q for x in dirs for q in [x, *x.parents] if inside(self.home, q)}, key=lambda q: -len(q.parts)):
            if str(d.relative_to(self.home)) not in keep.BIG:
                try:
                    d.rmdir()
                except OSError:
                    pass
        self.s.update(removed=n + int(self.s.get("removed") or 0), left=kept)

    # 5
    def copies(self) -> None:
        if not self.s["files"]:
            return
        u = self.d.base / "home-undo"
        for x in sorted(u.iterdir()) if u.is_dir() else []:
            drop(x)

    # 6
    def systems(self) -> None:
        keepers = {self.i["home_subvol"].strip("/"), "stumfos", ""}
        for x in self.s["systems"]:
            if not x["id"].startswith("folder:"):
                continue
            n = x["path"].strip("/")
            if n in keepers or n.startswith("stumfos/") or any(k and k.startswith(n + "/") for k in keepers) or ".." in n.split("/"):
                raise Stop(f"{n} belongs to STUMF OS, so it stays.")
            if (self.d.top / n).exists():
                self.say(f"Removing {x['name']}.")
                nested = [ln.split(" path ", 1)[1] for ln in run("btrfs", "subvolume", "list", self.d.top).stdout.splitlines() if " path " in ln]
                for y in sorted((y for y in nested if y.startswith(n + "/")), key=len, reverse=True):
                    drop(self.d.top / y)
                drop(self.d.top / n)

    # 7
    def parts(self) -> None:
        want = [x for x in self.s["systems"] if x["id"].startswith("part:")]
        if not want:
            return
        now = {y["id"]: y for y in parts(self.i)[0]}
        for x in want:
            y = now.get(x["id"])
            if y is None:                       # joined before the power went, or no longer there
                continue
            if y["size"] != x["size"] or not is_ours_drive(y["path"], self.i):
                raise Stop(f"{x['name']} isn't the part you saw any more, so it stays.")
            if y["size"] < 256 << 20:
                must("wipefs", "-a", "-q", y["path"], why=f"{x['name']} couldn't be removed")      # too small to be worth joining
                continue
            self.say(f"Removing {x['name']} and adding its room.")
            must("wipefs", "-a", "-q", y["path"], why=f"{x['name']} couldn't be removed")
            must("btrfs", "device", "add", "-f", y["path"], self.d.top, why="Its room couldn't be added")

    # 8
    def startup(self) -> None:
        if not any(x["kind"] == "system" for x in self.s["systems"]):
            return
        g = self.d.grub
        root = g.parent
        gone = [f"subvol={x['path'].strip('/')}" for x in self.s["systems"] if x["id"].startswith("folder:")]
        for p in (root / "loader/entries").glob("*.conf"):
            if any(re.search(re.escape(g_) + r"(?![\w/.-])", p.read_text(errors="replace")) for g_ in gone):
                p.unlink()                      # a removed system isn't offered any more, the ones that stay are
        if not _others(self.d, self.i):
            for p in [*(root / "loader/entries").glob("*.conf"), *root.glob("vmlinuz-*"), *root.glob("initramfs-*"), *root.glob("System.map-*"), *root.glob("config-*"), *root.glob(".vmlinuz-*")]:
                p.unlink(missing_ok=True)
        firmware(self.s["systems"])

    # 9
    def proof(self) -> None:
        run("btrfs", "filesystem", "sync", self.d.top)
        run("btrfs", "subvolume", "sync", self.d.top, timeout=900)
        was = read_json(self.sums, {}) or {}
        now = keep.counts(self.home)
        bad = [r for r, h in was.get("files", {}).items() if not _same(self.home / r, self.at / "home" / r, h)]
        lost = [k for k in was.get("counts", {}).get("keys", []) if k not in now["keys"]]
        short = [f for f, n in was.get("counts", {}).get("databases", {}).items() if isinstance(n, int) and not isinstance(now["databases"].get(f), int)]
        for r in bad:                           # it was there and whole when the copy was made: put it back
            b = self.home / r
            b.parent.mkdir(parents=True, exist_ok=True)
            run("cp", "-a", "--reflink=auto", self.at / "home" / r, b)
        u = shutil.disk_usage(self.d.top)
        self.s["result"] = {"checked": len(was.get("files", {})), "put_back": bad, "keys": len(now["keys"]), "keys_missing": lost, "databases": len(now["databases"]), "databases_missing": short,
                            "free": u.free, "total": u.total, "gained": max(0, u.free - int(self.s.get("free_before") or 0))}

    def go(self) -> Dict[str, Any]:
        do = {"check": self.check, "copy": self.copy, "stand": self.stand, "files": self.remove_files, "copies": self.copies, "systems": self.systems, "parts": self.parts, "startup": self.startup, "proof": self.proof}
        at = self.s["phase"]
        for p in PHASES[PHASES.index(at) if at in PHASES else 0:]:
            if p in ("stand", "systems", "parts", "startup") and not self.s["systems"]:
                continue
            self.step(p)
            self.say(SAY[p])
            cut(p)
            do[p]()
        self.step("done", ended=int(time.time()))
        return self.s


def cut(phase: str) -> None:
    """The lab's power cut: only on the test machine, and only when its test drive asks for it."""
    f = Path("/run/lab-cut-at")
    if f.exists() and f.read_text().strip() == phase and Path("/dev/disk/by-label/LABTEST").exists():
        print("@@cut", flush=True)
        with open("/dev/ttyS1", "w") as o:
            o.write("\n@@cut\n")
        time.sleep(60)


def inside(home: Path, p: Path) -> bool:
    """p is really in the home folder: no link on the way leads out of it."""
    try:
        return p != home and os.path.realpath(p.parent) == os.path.join(os.path.realpath(home), os.path.relpath(p.parent, home)).removesuffix("/.") and ".." not in p.relative_to(home).parts
    except ValueError:
        return False


def _same(now: Path, copy: Path, was: str) -> bool:
    """STUMF works on while this runs, so a file of his may have changed; it's lost only when it's gone or doesn't open."""
    if not os.path.lexists(now):
        return False
    try:
        return keep.fingerprint(now) == was or not keep.opens(now) or bool(keep.opens(copy))
    except OSError:
        return False


def drop(p: Path) -> None:
    run("btrfs", "property", "set", "-ts", p, "ro", "false")
    must("btrfs", "subvolume", "delete", p, why=f"{p.name} couldn't be removed")


@contextmanager
def writable(v: Path) -> Iterator[Path]:
    ro = run("btrfs", "property", "get", "-ts", v, "ro").stdout.strip() == "ro=true"
    if ro:
        must("btrfs", "property", "set", "-ts", v, "ro", "false", why="An earlier version couldn't be opened")
    try:
        yield v
    finally:
        if ro:
            run("btrfs", "property", "set", "-ts", v, "ro", "true")


def is_ours_drive(path: str, i: Dict[str, Any]) -> bool:
    for d in blocks():
        L = _flat(d)
        if any(x["path"] == path for x in L):
            return d.get("tran") != "usb" and any((x.get("uuid") or "") == i["btrfs_uuid"] for x in L)
    return False


def _others(d: "boot.Disk", i: Dict[str, Any]) -> bool:
    """Is there still another system that this startup menu starts?"""
    return any(x["kind"] == "system" for x in folders(d.top, i)) or any(x["kind"] == "system" and x["name"] != "Windows" for x in parts(i)[0])


OWN = '''# STUMF OS starts this PC. Written when the last Fedora beside it was removed; Fedora's own menu is in grub.cfg.before-stumf-os.
insmod part_gpt
insmod ext2
insmod btrfs
insmod all_video
insmod gfxterm
set timeout_style=menu
set timeout=3
set default=stumf-os
if [ -f "${config_directory}/stumf-os.cfg" ]; then source "${config_directory}/stumf-os.cfg"; fi
if [ "${default}" = "0" ]; then set default=stumf-os; fi
set timeout=3
menuentry "This PC's firmware settings" --id firmware { fwsetup }
'''


def own_menu(d: "boot.Disk") -> None:
    """The menu that starts STUMF OS by itself. Written, and checked, before the old system goes."""
    g = d.grub / "grub.cfg"
    if g.exists() and OWN not in g.read_text(errors="replace"):
        shutil.copy2(g, d.grub / "grub.cfg.before-stumf-os")
    t = d.grub / "grub.cfg.try"
    write_text(t, OWN)
    if shutil.which("grub2-script-check"):
        r = run("grub2-script-check", t)
        if r.returncode:
            t.unlink()
            raise Stop("The new startup menu didn't pass its check, so nothing was removed.")
    os.replace(t, g)
    d.set_env(default="1", next="")
    d.write_menu()
    run("restorecon", "-F", g)
    os.sync()


def firmware(gone: List[Dict[str, Any]]) -> None:
    """The PC's own list of what it can start: entries of a removed Windows go, and ours comes first."""
    if not shutil.which("efibootmgr") or not os.path.isdir("/sys/firmware/efi/efivars"):
        return
    t = run("efibootmgr").stdout
    win = any(x["name"] == "Windows" for x in gone)
    order = re.search(r"^BootOrder: (\S+)", t, re.M)
    mine = [m.group(1) for m in re.finditer(r"^Boot([0-9A-F]{4})\*? .*(?:shimx64|\\EFI\\fedora\\)", t, re.M | re.I)]
    for m in re.finditer(r"^Boot([0-9A-F]{4})\*? .*(?:Windows Boot Manager|\\EFI\\Microsoft)", t, re.M | re.I) if win else []:
        run("efibootmgr", "-q", "-b", m.group(1), "-B")
    if mine and order:
        L = [x for x in order.group(1).split(",")]
        new = mine[:1] + [x for x in L if x not in mine[:1]]
        if new != L:
            run("efibootmgr", "-q", "-o", ",".join(new))


def mend(paths: List[str]) -> List[str]:
    """Put the newest good copy in place of a damaged file. The damaged one stays beside it."""
    i = _install()
    home, _ = home_now(i)
    done = []
    with boot.disk() as d:
        w = Work(d, {"id": "mend", "accept": []}, lambda t: None)
        for r in paths:
            c = keep.good_copy(home, r, w._undo())
            p = home / r
            if not inside(home, p) or c is None or not keep.opens(p):
                continue
            os.replace(p, p.with_name(p.name + ".damaged"))
            shutil.copy2(c, p)
            os.chown(p, i["uid"], -1)
            done.append(r)
    return done


@contextmanager
def quiet() -> Iterator[None]:
    """STUMF writes nothing while his files are checked, copied and compared."""
    from .health import as_owner
    was = as_owner("systemctl", "--user", "is-active", "stumf").stdout.strip() == "active"
    if was:
        as_owner("systemctl", "--user", "stop", "stumf", timeout=90)
    try:
        yield
    finally:
        if was:
            as_owner("systemctl", "--user", "start", "stumf")


def go(say: Callable[[str], None] = print) -> Dict[str, Any]:
    """Start, or go on after a power cut."""
    s = read_json(STATE, {}) or {}
    if not s.get("phase") or s["phase"] in ("done", "stopped", "wait"):
        return s
    with only_one("update"), quiet(), boot.disk() as d:
        try:
            s = Work(d, s, say).go()
        except Stop as e:
            note("space", "Making room stopped.", False, str(e))
            raise
    r = s.get("result") or {}
    note("space", f"Made room: {r.get('gained', 0) / 1e9:.0f} GB more is free.", not (r.get("put_back") or r.get("keys_missing") or r.get("databases_missing")),
         f"{s.get('removed', 0)} files and {len(s['systems'])} other parts were removed. {r.get('checked', 0)} files STUMF needs were compared before and after.")
    return s


def all_there() -> bool:
    """Nothing is erased before every key and everything else of STUMF was found again after the install."""
    from . import carry
    return not (VAR / carry.RECORD).exists() or bool(carry.state().get("ok"))


def after_start(ok: bool) -> None:
    """From the health check: a clean-up confirmed on the USB stick begins only after STUMF OS's first good start with STUMF answering."""
    s = read_json(STATE, {}) or {}
    if s.get("phase") == "wait" and ok and _install().get("v3") and not _install().get("v3_later") and all_there():
        s["phase"] = PHASES[0]
        write_json(STATE, s, 0o600)
    if s.get("phase") in PHASES:
        run("systemctl", "start", "--no-block", "stumf-os-space.service")
    with_old = [p for p in (VAR / "space").glob("*.gz")] if s.get("phase") == "done" and time.time() - s.get("ended", 0) > 7 * 86400 else []
    if with_old:                                # a week later the second copy goes too
        with boot.disk() as d:
            for x in sorted((d.base / "keep").iterdir()) if (d.base / "keep").is_dir() else []:
                drop(x)
        for p in with_old:
            p.unlink()


def main(a: List[str]) -> int:
    """stumf-os space [look|go|resume]: the same thing as the buttons, in words."""
    if a[:1] == ["resume"]:
        go(lambda t: print(t, flush=True))
        return 0
    if a[:1] == ["gate"]:
        print(gate() or "ready")
        return 0
    if a[:1] == ["state"]:
        print(json.dumps(read_json(STATE, {})))
        return 0
    if a[:1] == ["look"]:
        print(json.dumps(look(a[1:])))
        return 0
    if a[:1] == ["confirm"]:                    # from the daemon: one line of JSON on standard input
        import sys
        d = json.loads(sys.stdin.readline())
        why = gate()
        if why:
            raise Stop(why)
        if d.get("mend"):
            print(json.dumps({"mended": mend([str(x) for x in d["mend"]])}))
            return 0
        confirm(str(d["id"]), bool(d.get("files")), [str(x) for x in d.get("systems") or []], [str(x) for x in d.get("accept") or []])
        run("systemctl", "start", "--no-block", "stumf-os-space.service")
        print(json.dumps({"ok": True}))
        return 0
    print("Making room is in Settings, Storage: what stays, what goes and how much comes back.")
    return 0
