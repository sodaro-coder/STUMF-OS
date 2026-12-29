"""stumf-os: everything STUMF OS can do, by name. The Update Center, the startup services and STUMF use the same commands."""
from __future__ import annotations

import json
import os
import sys
import time
from typing import Any, Callable, Dict, List

from .common import Stop

HELP = """stumf-os COMMAND
  status                what is installed, what is waiting, how the PC is
  update                install what is waiting now (sudo); --look only looks
  carry                 what came along at the install, every key and file checked
  back [VERSION]        use the STUMF OS version before this one from the next start (sudo)
  v3 undo               take back the last STUMF V3 update (sudo)
  install NAME...       add a program from Fedora, with an undo point (sudo); remove NAME... takes it off
  undo-points           copies of the home folder; `find FILE` shows older versions, `bring POINT FILE` brings one back
  open NAME [FILE]      start an app: open browser, open terminal, open files
  desk files [FOLDER]   the file explorer
  eyes [off|on]         stop STUMF from looking at the screen, or let him again (Super+W does both)
  health | bench | security      check, measure, look at the locks
  tune [NAME]           PC Doctor's presets: work, gaming, ai, max, normal
  device                what is in this PC and what it's for: `device guest` makes it a plain Linux for somebody else that shares its power
  brain [state|get|ask WORDS|stop|remove]     this PC's own AI: how it is, get it, ask it something, unload it, take it off
  lend [state]          this PC's power for somebody's STUMF: how much right now and who gets it; link WORD (your STUMF shows it), pause [HOURS|start], resume, stop
  hardware              does everything in this PC work? sound, microphone, Wi-Fi, heat, drives; writes a report
  fedora                restart into the old Fedora once
  space look            what is on the drive that STUMF doesn't use, and how much room it takes (removing it is in Settings, Storage)
  history               what was updated, taken back or failed
"""


def show(d: Any) -> int:
    print(json.dumps(d, indent=1))
    return 0


def status(a: List[str]) -> int:
    from .daemon import ask
    from .manager import status as full
    d = full() if os.geteuid() == 0 else ask("status")
    if "--json" in a:
        return show(d)
    if d.get("error"):
        print(d["error"])
        return 1
    o, v, lt = d["os"], d["v3"], d["latest"]
    print(f"STUMF OS {o['stumf_os']} ({o['version']}), Fedora {o['fedora']}, kernel {o['kernel']}")
    print(f"STUMF V3 {v.get('version', '')} {v.get('head', '')[:8]} " + ("is running" if v.get("running") else "isn't answering") if v.get("here") else "STUMF V3 isn't on this PC")
    print(f"{lt.get('behind') or 0} STUMF V3 changes and {(d['fedora'] or {}).get('count') or 0} Fedora packages are waiting" + (", restart to use the new system" if d["restart"] else ""))
    if d["waits"] or lt.get("error"):
        print(d["waits"] or lt["error"])
    return 0


def v3_cmd(a: List[str]) -> int:
    from pathlib import Path

    from . import v3
    if a[:1] == ["undo"]:
        print("STUMF V3 is back at", v3.undo()[:8])
    elif a[:1] == ["install"]:
        print("STUMF V3 is at", v3.install("--force" in a)[:8])
    elif a[:1] == ["look"]:
        return show(v3.look())
    elif a[:1] == ["try-with"]:
        why = v3.try_with(Path(a[1]))
        if why:
            print(why)
            return 1
    else:
        return show(v3.installed())
    return 0


def undo_cmd(a: List[str]) -> int:
    from . import boot, snapshots
    uid = int(os.environ.get("SUDO_UID") or os.getuid())
    if a[:1] == ["find"] and len(a) > 1:
        return show(snapshots.find(a[1]))
    if a[:1] == ["bring"] and len(a) > 2:
        print("Brought back:", snapshots.restore(a[1], a[2], uid))
        return 0
    with boot.disk() as d:
        for x in snapshots.listing(d):
            print(x["id"])
    return 0


def open_cmd(a: List[str]) -> int:
    from . import apps
    x = apps.find(a[0]) if a else None
    if x is None:
        print(f"There's no app called {' '.join(a) or '?'}.")
        return 1
    apps.start(x, a[1:])
    return 0


def record(_a: List[str]) -> int:
    """Starts or stops a film of the whole screen in Videos (Ctrl and Print). STUMF V3's PC settings use the same unit (core/osbridge.py)."""
    import shutil
    import subprocess
    say = lambda t: subprocess.run(["notify-send", "-a", "STUMF OS", t])      # noqa: E731
    unit = "stumf-os-record"
    if subprocess.run(["systemctl", "--user", "-q", "is-active", unit]).returncode == 0:
        subprocess.run(["systemctl", "--user", "stop", unit])
        say("The recording is saved in Videos.")
        return 0
    d = os.path.expanduser("~/Videos")
    os.makedirs(d, exist_ok=True)
    room = shutil.disk_usage(d).free - (300 << 20)                # a film takes about 1.4 GB an hour, and never the last of the room
    if room < 40 << 20:
        say("There's no room for a recording.")
        return 1
    r = subprocess.run(["systemd-run", "--user", "--quiet", "--collect", f"--unit={unit}", "--description=Records the screen", "-p", f"RuntimeMaxSec={min(7200, room // 420000)}", "-p", "KillSignal=SIGINT", "-p", "TimeoutStopSec=20",
                        f"--setenv=WAYLAND_DISPLAY={os.environ.get('WAYLAND_DISPLAY', 'wayland-0')}", "wf-recorder", "-D", "-f", f"{d}/{time.strftime('Screen %Y-%m-%d %H.%M.%S')}.webm",
                        "-c", "libvpx", "-r", "24", "-p", "deadline=realtime", "-p", "cpu-used=8", "-p", "b=3M"])
    say("Recording the screen. Ctrl and Print stops it." if r.returncode == 0 else "This screen couldn't be recorded.")
    return r.returncode


def screenshot(a: List[str]) -> int:
    import subprocess
    d = os.path.expanduser("~/Pictures/Screenshots")
    os.makedirs(d, exist_ok=True)
    f = f"{d}/{time.strftime('%Y-%m-%d %H.%M.%S')}.png"
    cmd = ["grim"]
    if "--area" in a:
        g = subprocess.run(["slurp"], capture_output=True, text=True).stdout.strip()
        if not g:
            return 1
        cmd += ["-g", g]
    if subprocess.run([*cmd, f]).returncode:
        return 1
    with open(f, "rb") as i:
        subprocess.run(["wl-copy", "-t", "image/png"], stdin=i)
    subprocess.run(["notify-send", "-a", "STUMF OS", "-i", f, "Screenshot saved", "It's in Pictures and on the clipboard."])
    print(f)
    return 0


def stop_stumf(_a: List[str]) -> int:
    """The emergency stop. It works without STUMF, without AI and without a network: first his admin jobs, then his work, then, if he
    doesn't answer, his whole service."""
    import subprocess

    from . import device, v3
    from .daemon import ask
    if device.state()["mode"] == "guest":                    # there is no STUMF here: what can be stopped is the lending
        from . import power
        t = power.pause("start")                             # "" when it worked: the icon shows it, and nothing else says so
        if t:
            subprocess.run(["notify-send", "-a", "STUMF OS", "Sharing power", t])
        print(t or power.now()["short"])
        return 0
    ask("stop", timeout=15)
    subprocess.run(["pkill", "-x", "ydotool"])
    if v3.api("/api/estop", {"action": "stop", "reason": "Emergency stop on the PC"}, 6).get("error"):
        subprocess.run(["systemctl", "--user", "stop", "stumf"])
        t = "He didn't answer, so his whole service is off."
    else:
        t = "Everything he started by himself is stopped."
    subprocess.run(["notify-send", "-u", "critical", "-a", "STUMF OS", "STUMF is stopped", t + " Start him again from the desktop."])
    print(t)
    return 0


def go_stumf(_a: List[str]) -> int:
    import subprocess

    from . import v3
    from .daemon import ask
    ask("go", timeout=15)
    if v3.api("/api/estop", {"action": "resume"}, 6).get("error"):
        subprocess.run(["systemctl", "--user", "start", "stumf"])
    return 0


def main(argv: Any = None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    c, r = (a[0] if a else "help"), a[1:]

    def simple(mod: str, fn: str, *x: Any) -> Callable[[], int]:
        def go() -> int:
            import importlib
            out = getattr(importlib.import_module("stumfos." + mod), fn)(*x)
            return out if isinstance(out, int) else show(out)
        return go

    def back() -> int:
        from .daemon import ask
        d = ask("back", version=r[0] if r else "")
        print(f"From the next start: {d['version']}" if d.get("ok") else d.get("error"))
        return 0 if d.get("ok") else 1

    def fedora() -> int:
        from .daemon import ask
        d = ask("next", to="fedora")
        print(d.get("error") or "Restarting into Fedora.")
        return 0

    def desk() -> int:
        from .desk import send
        if r[:1] == ["files"]:                               # a folder from any program, or the explorer where it was left
            at = os.path.abspath(r[1].removeprefix("file://")) if len(r) > 1 and r[1] else ""
            d = send("page", page="files", **({"path": at} if at else {}))
            if d.get("error"):                               # no desktop of STUMF's to show them: the ordinary file manager does
                return open_cmd(["pcmanfm-qt", *([at] if at else [])])
        else:
            d = send(r[0] if r else "home", **({"page": r[1]} if len(r) > 1 else {}))
        if d.get("error"):
            print(d["error"], file=sys.stderr)
            return 1
        return 0

    def mcp() -> int:
        from .pc_mcp import main as m
        return m()

    def carried() -> int:
        from . import carry
        r = carry.state()
        if not r:
            print("There is no list of what came along on this PC.")
            return 1
        for x in r["lines"]:
            print(f"{'[ok]' if x['ok'] else '[NOT THE SAME]'} {x['name']}: {x['text']}" + "".join(f"\n      {w}" for w in x["why"]))
        return 0 if r["ok"] else 1

    def text(s: str) -> int:
        print(s)
        return 0
    cmds: Dict[str, Callable[[], int]] = {
        "status": lambda: status(r), "update": simple("manager", "update", r), "back": back, "v3": lambda: v3_cmd(r), "dnf": simple("pkg", "dnf", r),
        "install": simple("pkg", "dnf", ["install", "-y", *r]), "remove": simple("pkg", "dnf", ["remove", "-y", *r]), "undo-points": lambda: undo_cmd(r), "find": lambda: undo_cmd(["find", *r]),
        "bring": lambda: undo_cmd(["bring", *r]), "snapshot": lambda: text(__import__("stumfos.snapshots", fromlist=["x"]).make("hourly" if "--auto" in r else "by-hand")), "open": lambda: open_cmd(r),
        "apps": lambda: show(__import__("stumfos.apps", fromlist=["x"]).listing()), "menu": lambda: text(__import__("stumfos.apps", fromlist=["x"]).menu_xml()), "health": simple("health", "look"),
        "bench": simple("bench", "go", "--full" in r), "security": simple("security", "go"), "hardware": simple("hardware", "ask"), "hardware-auto": simple("hardware", "main", r), "fedora": fedora, "history": lambda: show(__import__("stumfos.common", fromlist=["x"]).history(50)),
        "space": simple("space", "main", r), "install-pc": simple("onto", "main", r), "safe-copy": simple("safecopy", "main", r), "home": simple("home", "main", r), "device": simple("device", "main", r), "setup": simple("setup_ui", "main", r), "first": simple("onto", "first"), "daemon": simple("daemon", "main"), "check-start": simple("health", "check_start"), "finish": simple("osupdate", "finish"), "finish-labels": simple("labels", "finish"), "live-setup": simple("live", "setup"), "live-zone": simple("live", "find_zone"), "rescue": simple("rescue", "main"), "repair-pc": simple("live", "repair", r),
        "v3-path": lambda: text(str(__import__("stumfos.v3", fromlist=["x"]).path())), "desk": desk, "eyes": lambda: text(__import__("stumfos.desk", fromlist=["x"]).eyes(r[0] if r else "toggle")), "screens": simple("desk", "screens"), "screenshot": lambda: screenshot(r), "record": lambda: record(r), "stop-stumf": lambda: stop_stumf(r), "go-stumf": lambda: go_stumf(r),
        "carry": carried, "brain": simple("brain", "main", r), "chat": simple("chat", "main", r), "lend": simple("lend", "main", r), "tune": simple("tune", "main", r), "input": simple("inputs", "main", r), "mcp": mcp, "help": lambda: text(HELP),
    }
    fn = cmds.get(c)
    if fn is None:
        print(HELP)
        return 2
    try:
        return fn() or 0
    except Stop as e:
        print(e, file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
