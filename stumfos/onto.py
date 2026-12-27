"""Installing from the USB stick, onto the one PC that has the owner's STUMF on it.

Two choices: beside the Fedora that is there, or instead of everything. In both the same installer runs, inside that Fedora, so it takes along
the account, Wi-Fi, printers and Tailscale's name, and Fedora's startup menu gets STUMF OS. "Instead of everything" changes nothing else at
this moment: what the owner confirmed on the screen is written down, and STUMF OS removes it after its own first good start on this PC, with
STUMF answering from his own data (space.py). Until then the old system is still there to go back to.

A PC without his STUMF on it (the laptop) is never offered either one. There it's a drive of its own, or room beside Windows: whole.py."""
from __future__ import annotations

import getpass
import json
import os
import re
import shutil
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, Iterator, List

from . import boot, carry, health, keep, live, safecopy, space
from .common import RUN, Stop, must, note, read_json, run, write_json, write_text

AT = RUN / "pc"
FOUND = RUN / "found"                            # whole versions of damaged files, on their way into place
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


def finished(top: Path) -> bool:
    """Is there a STUMF OS on that drive that got as far as the startup menu? What a stopped install left behind isn't one: the next install
    clears it away. Nor is one that never started well. The list of systems is written in the last step."""
    s = (read_json(top / "stumfos/state.json", {}) or {}).get("systems") or {}
    return any((top / "stumfos/sys" / v).is_dir() and x.get("state") != "failed" for v, x in s.items())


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
                                            "installed": finished(at)})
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
            if run("umount", p).returncode:              # really closed where it can be, so the drive can be opened with other rules after this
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
        try:
            if kind != "lock" or not sys.stdin.isatty():
                return input(q)
            a = getpass.getpass(q)                   # not shown while he types it, so he types it twice
            if a and getpass.getpass("The same once more: ") != a:
                raise Stop("The two weren't the same. Nothing was copied.")
            return a
        except EOFError:
            return ""

    def show(self, kind: str, **more: Any) -> None:
        pass


class Window(Words):
    """The same installer with a window in front (setup_ui.py): one line of JSON for everything it says, asks and shows, one for each answer."""
    window = True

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


def replace_plan(i: Dict[str, Any], ask: Callable[..., Any] = Words().ask, say: Callable[[str], None] = Words().say, accept: Iterable[str] = ()) -> Dict[str, Any]:
    """Show it, let him add files to keep, and take his ERASE. Nothing is changed here. `accept`: damaged files he went on without; they stay where they are."""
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
                    return space.confirm(lk["id"], True, [x["id"] for x in lk["systems"] if x["pick"] and x["id"] not in off], accept, wait=True)
                if not more:
                    raise Stop("Nothing was changed.")
                continue
            a = a.strip()
            if a == "ERASE":
                return space.confirm(lk["id"], True, [x["id"] for x in lk["systems"] if x["pick"]], accept, wait=True)
            if a == "ALL":
                for x in lk["home"]["remove"]:
                    say(f"    {gb(x['size']):>9}  {x['path']}")
                a = ask("Type a place to keep, ERASE to go on, or press Enter to stop: ").strip()
                if a == "ERASE":
                    return space.confirm(lk["id"], True, [x["id"] for x in lk["systems"] if x["pick"]], accept, wait=True)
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


def whole_ones(i: Dict[str, Any], wrong: List[Dict[str, Any]], say: Callable[[str], None] = print) -> None:
    """For each file that can't be trusted: is there a whole one to put in its place? First what lies on the drive past its own check, when
    that makes sense from end to end (nothing is newer), then the newest whole copy in STUMF's own backups."""
    shutil.rmtree(FOUND, ignore_errors=True)
    L = [x for x in wrong if not x.get("key") and "drive can't read" in x["why"]]
    if L:
        try:
            with safecopy.raw_home(i) as h:
                for x in L:
                    f = h / x["path"]
                    if f.is_file() and f.stat().st_size < shutil.disk_usage(RUN).free * .4 and not safecopy.raw_copy(f, FOUND / x["path"]) and safecopy.sound(FOUND / x["path"], x["path"]):
                        x["from"], x["is"] = str(FOUND / x["path"]), "the same file, read past the drive's own check: it's whole"
                    else:
                        (FOUND / x["path"]).unlink(missing_ok=True)
        except Stop as e:
            say(str(e))
    for x in wrong:
        if not x.get("from") and x.get("copy"):
            x["from"], x["is"] = x["copy"], "a whole copy from " + time.strftime("%b %-d, %-I:%M %p", time.localtime(x["copy_t"]))


def comes_along(i: Dict[str, Any], ask: Callable[..., Any] = Words().ask, say: Callable[[str], None] = Words().say) -> Dict[str, Any]:
    """Every key and everything else of STUMF on that PC, read before anything is changed. What the drive can't read is named; where a whole
    copy is found he can have it put in place, and the damaged one stays beside it."""
    say("Reading and opening everything of STUMF. Nothing is changed.")
    mended = False
    while True:
        with opened(i, False):
            home = AT / "home" / i["user"]
            app = home / "stumf/STUMF.v2"
            r = carry.inventory(home, app if app.exists() else None, root=AT)
            code = safecopy.code_state(app)
            for x in r["wrong"]:
                if x.get("copy"):
                    x["copy_t"] = os.stat(x["copy"]).st_mtime
        carry.show(r, say)
        if code:
            say("\n" + safecopy.code_line(code))
        if not r["wrong"]:
            break
        whole_ones(i, r["wrong"], say)
        can = [x for x in r["wrong"] if x.get("from")]
        say(f"\nTHIS CAN'T BE READ ({len(r['wrong'])})")
        L = [{"name": x["name"] if x.get("key") else x["path"], "why": x["why"], "is": x.get("is", "")} for x in r["wrong"]]
        for x in L:
            say(f"  {x['name']}: {x['why']}" + (f". Found: {x['is']}" if x["is"] else ". No whole copy was found"))
        q = (f"\nType MEND to put the {len(can)} whole ones in place (the damaged ones stay beside them), GO" if can and not mended else "\nType GO") + " to go on without these, or press Enter to stop: "
        a = str(ask(q, "damaged", list=L, can=len(can) if not mended else 0)).strip()
        if a == "MEND" and can and not mended:
            live.unlock(i["drive"])
            with opened(i, False) as root:        # the copies in his backups lie on that drive: out of it first, it can't be open both ways
                for x in can:
                    if x["from"].startswith(str(root)):
                        t = FOUND / x["path"]
                        t.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copyfile(x["from"], t)
                        x["from"] = str(t)
            with opened(i, True):
                for x in can:
                    keep.put_copy(Path(x["from"]), AT / "home" / i["user"] / x["path"], i["uid"])
            shutil.rmtree(FOUND, ignore_errors=True)
            live.protect_drives()
            note("live", f"Put {len(can)} whole copies in the place of damaged files of STUMF.", True)
            say(f"{len(can)} whole copies are in place. Reading everything once more.")
            mended = True
            continue
        shutil.rmtree(FOUND, ignore_errors=True)
        if a != "GO":
            raise Stop(f"{len(r['wrong'])} of STUMF's files or keys can't be read, so nothing was installed" + (". The whole copies you chose are in place." if mended else " or changed."))
        r["accepted"] = [x["path"] for x in r["wrong"] if not x.get("key")]          # one key that didn't open doesn't excuse the whole settings file
        break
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
    """Was this started by STUMF's own service? Installing and erasing is the owner's alone. `sudo` can move itself into a
    session of its own, so every program above this one is asked too."""
    d, seen = f.parent, set()
    while True:
        try:
            if re.search(r"/stumf(-voice|-node)?\.service", f.read_text()):
                return True
            up = int(re.search(r"^PPid:\s*(\d+)", (d / "status").read_text(), re.M).group(1))
        except (OSError, AttributeError, ValueError):
            return False
        if up <= 1 or up in seen:
            return False
        seen.add(up)
        d = d.parent / str(up)
        f = d / "cgroup"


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


def choose(i: Dict[str, Any], w: Words) -> str:
    """1, 2 or '' to stop. A locked copy on the stick can be made first, as often as he likes."""
    w.say(f"This is your PC: STUMF is on {i['model']} ({gb(i['size'])}), in {i['name']}, account {i['user']}.\n")
    saved = False
    while True:
        w.say("  1. Beside Fedora. Nothing is erased. You pick STUMF OS or Fedora when the PC starts.")
        w.say("  2. Instead of everything. Keeps STUMF and all he uses, erases the other systems and your other files.")
        w.say("     You see the whole list first. They're erased only after STUMF OS has started well on this PC.")
        w.say("  3. First save a locked copy of STUMF onto this stick." + (" (done)" if saved else ""))
        a = str(w.ask("\nNumber (Enter: stop): ", "way", pc={k: i[k] for k in ("model", "size", "name", "user")}, saved=saved)).strip()
        if a != "3":
            return a if a in ("1", "2") else ""
        try:
            saved = safecopy.offer(i, w, True) or saved
        except Stop as e:
            w.say(str(e))
            w.ask("Press Enter to go back: ", "failed", why=str(e))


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
        from . import whole
        return whole.talk(w)
    i = L[0]
    if i["installed"]:
        raise Stop("STUMF OS is on this PC already. It updates itself. If it doesn't start, use Repair.")
    a = choose(i, w)
    if not a:
        say("Nothing was changed.")
        w.show("stop", t="Nothing was changed.")
        return 1
    rec = comes_along(i, w.ask, say)
    w.show("along", lines=carry.lines(rec))
    s: Dict[str, Any] = {}
    if a == "2":
        boot.PC.clear()
        boot.PC.update(i)
        s = replace_plan(i, w.ask, say, rec.get("accepted") or ())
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
