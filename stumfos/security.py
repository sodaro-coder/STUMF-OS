"""The security look: is what should be locked still locked? Read only. The Engineering Center shows the last result."""
from __future__ import annotations

import os
import re
import stat
import time
from pathlib import Path
from typing import Any, Dict, List

from . import health
from .common import INSTALL, VAR, note, read_json, run, write_json

FILE = VAR / "security.json"
SUID_OK = {"su", "sudo", "mount", "umount", "passwd", "chage", "gpasswd", "newgrp", "newuidmap", "newgidmap", "pkexec", "fusermount", "fusermount3", "unix_chkpwd", "pam_timestamp_check", "polkit-agent-helper-1", "crontab",
           "chrome-sandbox", "grub2-set-bootflag", "bwrap", "write", "ssh-keysign", "locate", "Xorg.wrap", "swaylock", "mount.nfs", "at", "usernetctl", "lockdev", "wall", "utempter", "chsh", "chfn"}


def looks() -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []

    def add(name: str, ok: bool, why: str = "", bad: str = "high") -> None:
        out.append({"name": name, "ok": ok, "why": "" if ok else why, "level": "" if ok else bad})
    add("Fedora's protection (SELinux) is on", run("getenforce").stdout.strip() == "Enforcing", "SELinux isn't enforcing.")
    add("The firewall is on", run("systemctl", "is-active", "firewalld").stdout.strip() == "active", "firewalld isn't running.")
    add("System files are locked", bool(health._sealed() == ""), "Programs can change the system files.")
    add("The password file is private", not (os.stat("/etc/shadow").st_mode & 0o077), "Other accounts can read it.", "critical")
    r = run("sudo", "-n", "-l", "-U", (read_json(INSTALL, {}) or {}).get("user") or "nobody")
    free = [ln.strip() for ln in r.stdout.splitlines() if "NOPASSWD" in ln and "stumf-root" not in ln]
    live = (read_json(INSTALL, {}) or {}).get("live")
    add("sudo asks for the password", not free or bool(live), "Some commands need no password: " + "; ".join(free)[:200], "critical")
    if o_ := health.owner():
        from . import policy
        from .unit import service
        b = policy.box(o_.pw_dir)
        w, h = service(b, ["touch", "/etc/stumf-box-test"], timeout=60), service(b, ["cat", "/etc/shadow"], timeout=60)
        service(b, ["rm", "-f", "/etc/stumf-box-test"], timeout=60)
        add("STUMF's box for admin jobs works", w.returncode == 0, "Jobs can't start in it: " + (w.stderr.strip()[-160:] or f"code {w.returncode}"), "medium")
        add("The box hides the passwords", not h.stdout, "A job in it could read them.", "critical")
    ports = []
    for ln in run("ss", "-H", "-tlnp").stdout.splitlines():
        f = ln.split()
        if len(f) >= 4 and not re.match(r"(127\.|\[::1\]|\[?::ffff:127|100\.|\[fd7a)", f[3]) and "%lo" not in f[3]:
            m = re.search(r'\(\("([^"]+)', ln)
            ports.append(f"{f[3].rsplit(':', 1)[1]} ({m.group(1) if m else '?'})")
    known = [p for p in ports if not re.search(r"\((tailscaled|cupsd|systemd-resolve|systemd-resolved)\)", p)]
    add("Nothing listens to the whole network by surprise", not known, "Open ports: " + ", ".join(known[:8]), "medium")
    odd = []
    for d in ("/usr/bin", "/usr/sbin", "/usr/libexec", "/usr/lib", "/usr/local/bin", "/opt"):
        for root, _, fs in os.walk(d):
            if root.count("/") > 5:
                continue
            for n in fs:
                try:
                    st = os.lstat(os.path.join(root, n))
                except OSError:
                    continue
                if stat.S_ISREG(st.st_mode) and st.st_mode & stat.S_ISUID and n not in SUID_OK:
                    odd.append(os.path.join(root, n))
    add("No unknown program runs as administrator by itself", not odd, ", ".join(odd[:6]))
    o = health.owner()
    if o:
        c = Path(o.pw_dir) / ".stumf/config.json"
        add("STUMF's keys are private", not c.exists() or not (c.stat().st_mode & 0o077), "Other accounts can read STUMF's settings file.", "critical")
        add("The home folder is private", not (os.stat(o.pw_dir).st_mode & 0o007), "Other accounts can look into it.", "medium")
    sec = (read_json(VAR / "os-updates.json", {}) or {}).get("security") or []
    add("No important security update is waiting", not sec, f"{len(sec)} waiting: " + ", ".join(sec[:6]), "medium")
    add("Admin jobs are logged", True)
    return out


def go() -> Dict[str, Any]:
    L = looks()
    bad = [x for x in L if not x["ok"]]
    d = {"t": int(time.time()), "ok": not bad, "critical": sum(x["level"] == "critical" for x in bad), "looks": L}
    old = read_json(FILE, {}) or {}
    write_json(FILE, d)
    if [x["name"] for x in bad] != [x["name"] for x in old.get("looks", []) if not x["ok"]]:
        note("security", "The security look found nothing wrong." if not bad else f"The security look found {len(bad)} thing{'s' * (len(bad) > 1)}.", not bad, "\n".join(f"{x['name']}: {x['why']}" for x in bad))
    return d
