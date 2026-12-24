"""`sudo` as STUMF sees it on STUMF OS (it is only on his service's PATH; the owner's own terminal has the real one).

    sudo -n something     goes to the admin helper: free and boxed jobs run at once, the rest answers "a password is required", exactly like
                          the real sudo, so STUMF's own "waits for your password" card appears
    plain sudo            the same when no terminal is there to type a password in; in a terminal the real sudo
    sudo -S               the real sudo, with the owner's real password
"""
from __future__ import annotations

import os
import sys
from typing import List

REAL = "/usr/bin/sudo"


def split(a: List[str]) -> tuple:
    """-> (options, command). Only the options STUMF uses are understood; anything else is left to the real sudo."""
    i = 0
    while i < len(a):
        if a[i] == "--":
            return a[:i], a[i + 1:]
        if not a[i].startswith("-"):
            break
        i += 2 if a[i] in ("-u", "-g", "-p", "-U", "-h", "-C", "-D", "-R", "-T") else 1
    while i < len(a) and "=" in a[i] and not a[i].startswith(("/", "-")) and a[i].split("=")[0].isidentifier():
        return a[:i] + ["!env"], a[i:]
    return a[:i], a[i:]


def main(a: List[str]) -> int:
    opts, cmd = split(a)
    if opts not in (["-n"], ["--non-interactive"]) and not (opts == [] and not sys.stdin.isatty()):       # plain sudo with nobody at a keyboard could only fail
        os.execv(REAL, [REAL, *a])
    if not cmd:
        return 0 if opts else 1
    from .daemon import ask
    sys.stdout.flush()
    r = ask("run", timeout=7200, fds=(0, 1, 2), argv=cmd, cwd=os.getcwd(), who="stumf")
    if r.get("offline"):
        os.execv(REAL, [REAL, *a])
    if r.get("ask"):
        print("sudo: a password is required", file=sys.stderr)
        print(f"STUMF OS asks the owner first: {r['ask']}.", file=sys.stderr)
        return 1
    if "code" in r:
        return int(r["code"])
    print(f"sudo: {r.get('error', 'refused')}", file=sys.stderr)
    return 1
