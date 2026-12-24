"""Adding or removing a program on STUMF OS. The system files are locked while it runs, so this makes an undo point of the whole system,
opens the lock for dnf alone, and writes the package down so the next system version has it too."""
from __future__ import annotations

import os
import sys
from typing import List

from . import boot
from .common import ETC, Stop, note, only_one, read_json, run, write_json

EXTRA = ETC / "extra-packages.json"
CHANGING = ("install", "remove", "erase", "reinstall", "autoremove", "downgrade")


def extras() -> dict:
    d = read_json(EXTRA, {}) or {}
    return {"add": sorted(set(d.get("add") or [])), "remove": sorted(set(d.get("remove") or []))}


def remember(do: str, names: List[str]) -> None:
    d = extras()
    add, rem = set(d["add"]), set(d["remove"])
    if do == "install":
        add |= set(names)
        rem -= set(names)
    elif do in ("remove", "erase"):
        rem |= set(names)
        add -= set(names)
    write_json(EXTRA, {"add": sorted(add), "remove": sorted(rem)})


def dnf(a: List[str]) -> int:
    words = [x for x in a if not x.startswith("-")]
    do = words[0] if words else ""
    if do in ("upgrade", "update", "distro-sync"):
        print("STUMF OS updates its system as a whole, so a bad update can be undone. Starting that instead.", flush=True)
        from .manager import update
        return update(["--now", "--os-only"])
    if do not in CHANGING:
        return os.spawnvp(os.P_WAIT, "/usr/bin/dnf5", ["dnf5", *a])
    if os.geteuid():
        print("This needs the administrator: put sudo in front.", file=sys.stderr)
        return 1
    v = boot.running()
    if not v:
        return os.spawnvp(os.P_WAIT, "/usr/bin/dnf5", ["dnf5", *a])
    with only_one("system"), boot.disk() as d:
        if boot.free_space(d.top) < 2 << 30:
            raise Stop("There's less than 2 GB free, so nothing was installed.")
        fed = v[1:3]
        undo = boot.new_version(fed, "undo")
        d.clone(v, undo)
        run("btrfs", "property", "set", "-ts", d.path(undo), "ro", "true")
        d.write_boot(undo)
        d.mark(undo, state="good", why="before: dnf " + " ".join(a)[:200])
        # the lock on /usr is opened in a private view of the file system, so only dnf sees it open
        cmd = ["unshare", "--mount", "--propagation", "private", "sh", "-c", 'mount -o remount,rw,bind /usr 2>/dev/null; exec /usr/bin/dnf5 "$@"', "dnf5", *a]
        if not any(x in ("-y", "--assumeyes") for x in a) and not sys.stdin.isatty():
            cmd.append("-y")
        cmd += ["--exclude=kernel*", "--exclude=shim*", "--exclude=grub2*"]
        before = run("rpm", "-qa").stdout.splitlines()
        code = os.spawnvp(os.P_WAIT, cmd[0], cmd)
        after = run("rpm", "-qa").stdout.splitlines()
        if sorted(before) == sorted(after):
            run("btrfs", "property", "set", "-ts", d.path(undo), "ro", "false")
            d.remove(undo)
            return code
        if code == 0:
            remember(do, words[1:])
        e = d.env()
        if e.get("stumf_good") == v:
            d.set_env(prev=undo)
        d.write_menu()
        d.prune(5)
    n = len(set(after) ^ set(before))
    note("apps", f"{do} {' '.join(words[1:])}: {n} packages changed." if code == 0 else f"{do} {' '.join(words[1:])} stopped half way.", code == 0,
         f"Undo: stumf-os back {undo}")
    return code
