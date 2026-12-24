"""Installing from the USB stick, onto the one PC that has the owner's STUMF on it.

Two choices: beside the Fedora that is there, or instead of everything. In both the same installer runs, inside that Fedora, so it takes along
the account, Wi-Fi, printers and Tailscale's name, and Fedora's startup menu gets STUMF OS. "Instead of everything" changes nothing else at
this moment: what the owner confirmed on the screen is written down, and STUMF OS removes it after its own first good start on this PC, with
STUMF answering from his own data (space.py). Until then the old system is still there to go back to.

A PC without his STUMF on it (the laptop) is never offered either one: there STUMF OS can only be tried."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List

from . import boot, carry, health, keep, live, space
from .common import RUN, Stop, must, note, read_json, run, write_json, write_text

AT = RUN / "pc"
IMAGE = live.STICK / "LiveOS/rootfs.img"
NEED = 9 << 30


def _fstab(f: Path) -> Dict[str, Dict[str, str]]:
    out = {}
    try:
        for ln in f.read_text().splitlines():
            w = ln.split("#")[0].split()
            if len(w) >= 4:
                out[w[1]] = {"dev": w[0], "fs": w[2], "opts": w[3]}
    except OSError:
        pass
    return out


def _sub(e: Dict[str, str]) -> str:
    m = re.search(r"subvol=/?([^,]+)", e.get("opts", ""))
    return m.group(1) if m else ""


def find() -> List[Dict[str, Any]]:
    """Fedoras on this PC's own drives that hold the owner's STUMF. Every drive is still read-only while this looks."""
    out, at = [], RUN / "look"
    at.mkdir(parents=True, exist_ok=True)
    for d in live.drives():
        for x in live._names(d) if not live.is_stick(d) and d.get("type") == "disk" else []:
            if x.get("fstype") != "btrfs" or run("mount", "-o", "ro,subvolid=5,rescue=nologreplay", x["path"], at).returncode:
                continue
            try:
                for ln in run("btrfs", "subvolume", "list", at).stdout.splitlines():
                    r = ln.split(" path ", 1)[-1]
                    if r.startswith("stumfos/") or "Fedora" not in space._os_name(at / r) or run("btrfs", "property", "get", "-ts", at / r, "ro").stdout.strip() == "ro=true":
                        continue
                    t = _fstab(at / r / "etc/fstab")
                    h, b = t.get("/home") or {}, t.get("/boot") or {}
                    hs = _sub(h)
                    if (x.get("uuid") or "-") not in h.get("dev", "") or not (at / hs).is_dir() or not b.get("dev", "").startswith("UUID="):
                        continue
                    for u in sorted(os.listdir(at / hs)):
                        p = at / hs / u
                        if (p / ".stumf").is_dir() and ((p / "stumf/STUMF.v2/stumf.py").is_file() or (p / ".config/systemd/user/stumf.service").is_file()):
                            ids = [ln2.split(":") for ln2 in (at / r / "etc/passwd").read_text().splitlines() if ln2.startswith(u + ":")]
                            if ids:
                                out.append({"drive": d["path"], "model": (d.get("model") or "drive").strip(), "size": int(d["size"]), "name": space._os_name(at / r), "btrfs_uuid": x["uuid"], "boot_uuid": b["dev"][5:],
                                            "grub_dir": "grub2", "root_subvol": r, "home_subvol": hs, "home_target": "/home", "var_subvol": _sub(t.get("/var") or {}) or r, "var_target": "/var" if t.get("/var") else "/",
                                            "user": u, "uid": int(ids[0][2]), "home_path": f"/home/{u}", "home_at": str(AT / "home" / u), "used": (at / r / "var/log/lastlog").stat().st_mtime if (at / r / "var/log/lastlog").exists() else 0,
                                            "installed": bool((at / "stumfos/sys").is_dir() and any((at / "stumfos/sys").iterdir()))})
            finally:
                run("umount", at)
    return sorted(out, key=lambda i: -i["used"])


@contextmanager
def opened(i: Dict[str, Any], write: bool) -> Iterator[Path]:
    """That Fedora with everything it mounts, under AT, the way it is when it runs."""
    AT.mkdir(parents=True, exist_ok=True)
    m: List[Path] = []
    o = "" if write else ",ro,rescue=nologreplay"

    def mnt(*a: Any, at: Path) -> None:
        at.mkdir(parents=True, exist_ok=True) if write or not at.exists() else None
        must("mount", *a, at, why="The PC's drive couldn't be opened")
        m.append(at)
    try:
        u = f"UUID={i['btrfs_uuid']}"
        mnt("-o", f"subvol={i['root_subvol']}{o}", u, at=AT)
        mnt("-o", f"subvol={i['home_subvol']}{o}", u, at=AT / "home")
        if i["var_target"] == "/var":
            mnt("-o", f"subvol={i['var_subvol']}{o}", u, at=AT / "var")
        mnt("-o", "rw" if write else "ro,noload", f"UUID={i['boot_uuid']}", at=AT / "boot")
        if write:
            for x in ("dev", "proc", "sys"):
                must("mount", "--rbind", f"/{x}", AT / x, why="The PC's drive couldn't be opened")
                must("mount", "--make-rslave", AT / x, why="The PC's drive couldn't be opened")
                m.append(AT / x)
            mnt("-t", "tmpfs", "-o", "mode=755", "tmpfs", at=AT / "run")
            mnt("--bind", "-o", "ro", live.STICK, at=AT / "run/stick")
        yield AT
    finally:
        os.sync()
        for p in reversed(m):
            run("umount", "-R", "-l", p)


def gb(n: float) -> str:
    return f"{n / 1e9:.1f} GB" if n < 20e9 else f"{n / 1e9:.0f} GB"


def table(L: List[Dict[str, Any]], n: int = 14, name: str = "path") -> str:
    big = sorted(L, key=lambda x: -x["size"])
    out = [f"    {gb(x['size']):>9}  {x[name]}{'/' if x.get('folder') else ''}" for x in big[:n]]
    if len(big) > n:
        out.append(f"    {gb(sum(x['size'] for x in big[n:])):>9}  in {len(big) - n} more")
    return "\n".join(out) or "    nothing"


def show(lk: Dict[str, Any], say: Callable[[str], None] = print) -> None:
    h = lk["home"]
    say("\nWHAT STAYS")
    say("  Everything of STUMF: his data, API keys, sign-ins, settings, code and backups, and every hidden settings folder of yours.")
    say(f"  Your files that STUMF uses ({len(h['used'])}):")
    say("\n".join(f"    {gb(x['size']):>9}  {x['path']}{'/' if x['folder'] else ''}" for x in h["used"]) or "    none found")
    if h["unsure"]:
        say(f"  Kept because STUMF may use them ({len(h['unsure'])}):")
        say("\n".join(f"    {gb(x['size']):>9}  {x['path']}" for x in h["unsure"]))
    if h["outside"]:
        say("  Copied out of the old system for STUMF: " + ", ".join(x["path"] for x in h["outside"][:12]))
    say("\nWHAT GOES FOR GOOD")
    say(f"  Your files that STUMF doesn't use ({gb(lk['back']['files'])}):")
    say(table(h["remove"]))
    go = [x for x in lk["systems"] if x["pick"]]
    say(f"  Systems and their parts ({gb(lk['back']['systems'])}):")
    say(table(go, 20, "name"))
    left = [x for x in lk["systems"] if not x["pick"]]
    if left:
        say("  Not touched, because STUMF OS can't tell what it is: " + ", ".join(x["name"] for x in left))
    if lk["elsewhere"]:
        say("  On other drives, not touched: " + ", ".join(f"{x['name']} ({x['drive']})" for x in lk["elsewhere"]))
    say(f"\nFREE ROOM   now {gb(lk['free'])}, afterwards about {gb(min(lk['total'], lk['free'] + lk['back']['files'] + lk['back']['systems'] - 5e9))}")
    for x in lk["sign_in_again"]:
        say("SIGN IN AGAIN   " + x)


class Words:
    """The installer in a terminal: it says things and asks."""
    def say(self, t: str = "") -> None:
        print(t, flush=True)

    def ask(self, q: str, kind: str = "", **more: Any) -> Any:
        return input(q)

    def show(self, kind: str, **more: Any) -> None:
        pass


class Window(Words):
    """The same installer with a window in front (setup_ui.py): one line of JSON for everything it says, asks and shows, one for each answer."""
    def _out(self, **d: Any) -> None:
        print("\x01" + json.dumps(d), flush=True)

    def say(self, t: str = "") -> None:
        self._out(k="say", t=t)

    def ask(self, q: str, kind: str = "", **more: Any) -> Any:
        self._out(k="ask", t=q.strip(), kind=kind, **more)
        r = json.loads(sys.stdin.readline() or '""')
        return r if isinstance(r, dict) else str(r)

    def show(self, kind: str, **more: Any) -> None:
        self._out(k=kind, **more)


def replace_plan(i: Dict[str, Any], ask: Callable[..., Any] = Words().ask, say: Callable[[str], None] = Words().say) -> Dict[str, Any]:
    """Show it, let him add files to keep, and take his ERASE. Nothing is changed here."""
    extra: List[str] = []
    off: List[str] = []                              # systems he wants to keep (only the window offers that)
    while True:
        say("\nLooking through this PC. This can take a few minutes. Nothing is changed.")
        with opened(i, False):
            lk = space.look(extra, lambda t: say("  " + t))
            show(lk, say)
            say("\nType the place of a file or folder to keep it too, like Documents/Taxes. Type ALL to read every file that goes.")
            a = ask("Type ERASE to go on, or press Enter to stop: ", "erase", list=lk, off=off)
            if isinstance(a, dict):                  # from the window: what he ticked, and the word he typed there
                more = [r for r in map(str, a.get("keep") or []) if r and r not in extra and os.path.lexists(AT / "home" / i["user"] / r) and ".." not in r.split("/")]
                off = [str(x) for x in a.get("off") or []]
                extra += more
                if not more and a.get("word") == "ERASE":
                    return space.confirm(lk["id"], True, [x["id"] for x in lk["systems"] if x["pick"] and x["id"] not in off], wait=True)
                if not more:
                    raise Stop("Nothing was changed.")
                continue
            a = a.strip()
            if a == "ERASE":
                return space.confirm(lk["id"], True, [x["id"] for x in lk["systems"] if x["pick"]], wait=True)
            if a == "ALL":
                for x in lk["home"]["remove"]:
                    say(f"    {gb(x['size']):>9}  {x['path']}")
                a = ask("Type a place to keep, ERASE to go on, or press Enter to stop: ").strip()
                if a == "ERASE":
                    return space.confirm(lk["id"], True, [x["id"] for x in lk["systems"] if x["pick"]], wait=True)
            if not a:
                raise Stop("Nothing was changed.")
            r = keep.Keep(AT / "home" / i["user"], i["home_path"])._rel(a)
            if os.path.lexists(AT / "home" / i["user"] / r):
                extra.append(r)
                say(f"  {r} stays.")
            else:
                say(f"  There's no {a} in your home folder.")


def hand_over(i: Dict[str, Any], s: Dict[str, Any]) -> None:
    """What he confirmed goes with the installed system; it does it after its first good start."""
    with boot.disk() as d:
        v = d.base / "var/lib/stumf-os"
        (v / "space").mkdir(parents=True, exist_ok=True, mode=0o700)
        shutil.copy2(space.LISTS / f"{s['id']}.gz", v / "space" / f"{s['id']}.gz")
        write_json(v / "space.json", s, 0o600)


def comes_along(i: Dict[str, Any], ask: Callable[..., Any] = Words().ask, say: Callable[[str], None] = Words().say) -> Dict[str, Any]:
    """Every key and everything else of STUMF on that PC, read before anything is changed."""
    with opened(i, False):
        home = AT / "home" / i["user"]
        app = home / "stumf/STUMF.v2"
        r = carry.before(home, app if app.exists() else None, say=say, ask=ask, root=AT)
    if r.get("code"):
        r["code"]["dir"] = f"{i['home_path']}/stumf/STUMF.v2"
    return r


def install(i: Dict[str, Any], s: Dict[str, Any], rec: Dict[str, Any], say: Callable[[str], None] = print) -> None:
    live.unlock(i["drive"])
    boot.PC.clear()
    boot.PC.update(i)
    if s and shutil_free(i) < NEED:
        say("There isn't room for STUMF OS yet, so the files you confirmed go first. STUMF's own are checked and copied before.")
        with opened(i, True), space.only_one("update"), boot.disk() as d:
            one = {**s, "phase": space.PHASES[0], "systems": []}
            space.Work(d, one, lambda t: say("  " + t)).go()
            s = {**s, "removed": one.get("removed", 0)}
    with opened(i, True) as r:
        write_text(r / "run/onto.sh", f"""set -e
mkdir -p /run/image && mount -o ro,loop /run/stick/LiveOS/rootfs.img /run/image
trap 'umount /run/image' EXIT
cp -r /run/image/usr/lib/stumf-os/installer /run/image/usr/lib/stumf-os/stumfos /run/ 2>/dev/null
python3 -I /run/installer/install.py --image /run/stick/LiveOS/rootfs.img --user {i['user']} --later --carried
""", 0o700)
        if subprocess.run(["chroot", str(r), "bash", "/run/onto.sh"], stdin=subprocess.DEVNULL).returncode:
            raise Stop("STUMF OS wasn't installed. The PC starts as before, and nothing was erased." if not s.get("removed") else "STUMF OS wasn't installed. The PC starts as before; the files you confirmed are gone.")
        with boot.disk() as d:
            v = d.base / "var/lib/stumf-os"
            v.mkdir(parents=True, exist_ok=True)
            write_json(v / carry.RECORD, rec, 0o600)
        if s:
            hand_over(i, {**s, "phase": "wait"})


def shutil_free(i: Dict[str, Any]) -> int:
    with boot.disk() as d:
        return boot.free_space(d.top)


def by_stumf(f: Path = Path("/proc/self/cgroup")) -> bool:
    """Was this started by STUMF's own service? Installing and erasing is the owner's alone."""
    try:
        return bool(re.search(r"/stumf(-voice|-node)?\.service", f.read_text()))
    except OSError:
        return False


def main(a: List[str] = ()) -> int:
    if not live.is_live():
        raise Stop("This is for the USB stick.")
    if by_stumf():
        raise Stop("Only the owner installs STUMF OS, from the desktop. STUMF himself can't.")
    w = Window() if "--window" in a else Words()
    try:
        return talk(w)
    except Stop as e:
        if not isinstance(w, Window):
            raise
        w.show("stop", t=str(e))
        return 1


def talk(w: Words) -> int:
    say = w.say
    say("INSTALL STUMF OS\n")
    if not live.released() and not Path("/dev/disk/by-label/LABTEST").exists():
        say("This copy is for trying STUMF OS. Its install tests aren't finished, so it doesn't install itself and nothing on this PC is changed.")
        say("The copy that installs comes after them.")
        w.show("stop", t="This copy is for trying STUMF OS. Its install tests aren't finished, so it doesn't install itself. Nothing on this PC is changed.")
        return 1
    say("Checking the stick itself first.")
    bad = live.whole()
    if bad:
        raise Stop(bad + ". Copy the file onto the stick again.")
    L = find()
    if not L:
        no = "Your STUMF isn't on this PC, so STUMF OS isn't installed here and nothing on it is erased. You can try everything from the stick."
        say(no)
        w.show("stop", t=no)
        return 1
    i = L[0]
    if i["installed"]:
        raise Stop("STUMF OS is on this PC already. It updates itself. If it doesn't start, use Repair.")
    say(f"This is your PC: STUMF is on {i['model']} ({gb(i['size'])}), in {i['name']}, account {i['user']}.\n")
    say("  1. Beside Fedora. Nothing is erased. You pick STUMF OS or Fedora when the PC starts.")
    say("  2. Instead of everything. Keeps STUMF and all he uses, erases the other systems and your other files.")
    say("     You see the whole list first. They're erased only after STUMF OS has started well on this PC.")
    a = str(w.ask("\nNumber (Enter: stop): ", "way", pc={k: i[k] for k in ("model", "size", "name", "user")})).strip()
    if a not in ("1", "2"):
        say("Nothing was changed.")
        w.show("stop", t="Nothing was changed.")
        return 1
    rec = comes_along(i, w.ask, say)
    w.show("along", lines=carry.lines(rec))
    s: Dict[str, Any] = {}
    if a == "2":
        boot.PC.clear()
        boot.PC.update(i)
        s = replace_plan(i, w.ask, say)
    elif str(w.ask("Type INSTALL to go on: ", "install")).strip() != "INSTALL":
        say("Nothing was changed.")
        w.show("stop", t="Nothing was changed.")
        return 1
    w.show("work")
    install(i, s, rec, say)
    note("live", "Installed STUMF OS from the stick" + (", instead of everything" if s else ", beside Fedora") + ".", True)
    end = "Take the stick out and restart. The first start is a test and takes a few minutes: STUMF is brought up to date in it."
    more = "When it has gone well, STUMF OS erases what you confirmed and tells you how much room there is." if s else ""
    say("\nDONE. " + end)
    if more:
        say(more)
    w.show("done", t=f"{end} {more}".strip())
    return 0


# ---- the first start after installing from the stick --------------------------------------------------------------------------------------------
def first() -> int:
    """STUMF himself is brought to the version that belongs to this STUMF OS, with his own installer: full backup, own checks, own way back."""
    from . import v3
    from .common import INSTALL
    i = read_json(INSTALL, {}) or {}
    if not i.get("v3_later"):
        return 0
    why = v3.first(i)
    if why:
        note("v3", "STUMF couldn't be brought up to date yet. It's tried again at the next start.", False, why)
        return 1
    write_json(INSTALL, {k: x for k, x in {**i, "v3": True}.items() if k != "v3_later"})
    note("v3", "STUMF is on the version that belongs to this STUMF OS.", True)
    health.came_along()
    space.after_start(True)
    return 0
