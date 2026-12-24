"""Repair mode: a plain menu on the text screen. It needs no desktop, no STUMF and no network. The owner's password opens it."""
from __future__ import annotations

import getpass
import os
import subprocess
import sys
import time
from typing import Callable, List, Tuple

from . import boot, hardware, health, live, v3
from .common import INSTALL, Stop, history, read_json, run


def allowed() -> bool:
    """The owner's own password, checked by the system. On a USB stick there is nothing of his to protect."""
    i = read_json(INSTALL, {}) or {}
    if i.get("live"):
        return True
    u = i.get("user", "")
    for _ in range(5):
        pw = getpass.getpass(f"\nPassword for {u}: ")
        r = subprocess.run(["setpriv", f"--reuid={u}", f"--regid={u}", "--init-groups", "sudo", "-k", "-S", "-p", "", "true"], input=pw + "\n", text=True, capture_output=True)
        if r.returncode == 0:
            return True
        print("That isn't right.")
        time.sleep(2)
    return False


def pick_system() -> None:
    with boot.disk() as d:
        e, L = d.env(), list(reversed(d.systems()))
        s = d.state()["systems"]
    for n, v in enumerate(L, 1):
        x = s.get(v) or {}
        print(f"  {n}. {v}  {'(in use)' if v == boot.running() else ''} {'(last good one)' if v == e.get('stumf_good') else ''} {x.get('state', '')} {x.get('why', '')[:60]}")
    a = input("Number to use from the next start (Enter: none): ").strip()
    if a.isdigit() and 0 < int(a) <= len(L):
        with boot.disk() as d:
            print("From the next start:", d.go_back(L[int(a) - 1]))


def menu() -> List[Tuple[str, Callable[[], object]]]:
    def fedora() -> None:
        with boot.disk() as d:
            d.set_env(next="fedora")
        run("systemctl", "reboot")

    def check() -> None:
        r = health.look()
        for c in r["checks"]:
            print(("  ok    " if c["ok"] else "  BAD   ") + c["name"] + ("  " + c["why"] if c["why"] else ""))
        for e in history(8):
            print("  ", time.strftime("%b %d %H:%M", time.localtime(e["t"])), e["title"])
    if live.is_live():
        return [("Put STUMF OS back on this PC's startup menu, or start an earlier version", live.repair), ("Check this PC's hardware and write the report on the stick", hardware.main),
                ("A command line", lambda: subprocess.call(["runuser", "-l", live.USER])), ("Restart", lambda: run("systemctl", "reboot")), ("Shut down", lambda: run("systemctl", "poweroff"))]
    return [("Go back to an earlier STUMF OS", pick_system), ("Take back the last STUMF V3 update", lambda: print("Back to", v3.undo()[:8])), ("Check this system", check),
            *([] if (read_json(INSTALL, {}) or {}).get("only") else [("Restart into the old Fedora", fedora)]), ("A command line", lambda: subprocess.call(["runuser", "-l", (read_json(INSTALL, {}) or {}).get("user", "root")])),
            ("Restart", lambda: run("systemctl", "reboot")), ("Shut down", lambda: run("systemctl", "poweroff"))]


def main() -> int:
    os.system("clear")
    print("STUMF OS repair mode\n")
    if not allowed():
        return 1
    while True:
        print()
        m = menu()
        for n, (t, _) in enumerate(m, 1):
            print(f"  {n}. {t}")
        try:
            a = input("\nNumber: ").strip()
        except EOFError:
            return 0
        if a.isdigit() and 0 < int(a) <= len(m):
            try:
                m[int(a) - 1][1]()
            except (Stop, OSError) as e:
                print(e)


if __name__ == "__main__":
    sys.exit(main())
