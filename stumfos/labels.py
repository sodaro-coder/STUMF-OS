"""SELinux labels on a new STUMF OS system.

The labels are written by the system that is running now (the old Fedora, or an older STUMF OS), and its kernel refuses a label that its own
rules don't know, for example for a program the old Fedora never had. That is right, and it isn't switched off or worked around. Those files are
written on a list and get their label on the new system's first start, by its own rules, before anything that uses them runs."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, List

from .common import Stop, redact, run, write_text

RULES = "/etc/selinux/targeted/contexts/files/file_contexts"
LATER = "/etc/stumf-os/labels-later"
UNKNOWN = re.compile(r"^(?:/usr/s?bin/)?setfiles:\s+Could not set context for (/.*):\s+Invalid argument$")
WHY = "Fedora's protection couldn't be set on the new files"
# without the right label on these the new system wouldn't start in the first place, so an old system that can't label them can't install it
NEEDED = re.compile(r"^/usr/(lib/systemd/systemd(-[a-z]+)?|bin/(bash|python3[.\d]*|login|mount|setfiles)|sbin/(setfiles|restorecon)|lib64/(libc|ld-linux[^/]*)\.so[.\d]*|lib/stumf-os/.*)$")


def refused(out: str) -> List[str]:
    """The files whose label the running kernel doesn't know. Stops on any other complaint."""
    files, other = [], []
    for ln in out.splitlines():
        m = UNKNOWN.match(ln.strip())
        if m:
            files.append(m.group(1))
        elif re.search(r"could not|unable|error|failed|denied", ln, re.I):
            other.append(ln.strip())
    if other or not files:
        raise Stop(f"{WHY} ({redact(' | '.join((other or out.splitlines())[-3:]))[-400:]})")
    need = [f for f in files if NEEDED.match(f)]
    if need:
        raise Stop(f"{WHY}: the system on this PC is too old to protect {need[0]}. Update it first.")
    return files


def label(new: Path, *where: Any, skip: Any = (), timeout: float = 1800) -> List[str]:
    """Label `where` inside the system at `new` by its own rules. Returns the files left for its first start (they're on its list)."""
    r = run("chroot", new, "setfiles", "-F", *[x for s in skip for x in ("-e", s)], RULES, *where, timeout=timeout)
    if not r.returncode:
        return []
    if r.returncode in (124, 127):
        raise Stop(f"{WHY} ({r.stderr})")
    files = refused(r.stdout + "\n" + r.stderr)
    f = Path(str(new) + LATER)
    had = f.read_text(encoding="utf-8").splitlines() if f.is_file() else []
    write_text(f, "\n".join(dict.fromkeys(had + files)) + "\n", 0o600)
    return files


def finish() -> int:
    """On the new system's first start, before its files are locked: the labels that had to wait."""
    f = Path(LATER)
    if not f.is_file():
        return 0
    r = run("setfiles", "-F", "-f", f, RULES, timeout=600)
    bad = r.stderr.strip() if r.returncode else ""
    if bad:
        raise Stop(f"{WHY} ({redact(bad)[-400:]})")
    f.unlink()
    return 0
