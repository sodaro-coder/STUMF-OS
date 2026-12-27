"""The one update run (Aaron, 2026-12-24: STUMF OS and STUMF V3 "should be intertwined and updated at the same time").

A V3 release names the STUMF OS it was tested with (release/pair.json). One run brings the PC to that pair:

    look -> does V3 change? does the OS side change? do Fedora's packages have security fixes, or is the weekly round due?
         -> V3 needs a newer STUMF OS: build that first; V3 follows by itself after the restart
         -> otherwise V3 now (his own updater, watched, taken back when he isn't well), and the system beside it for the next start

Both halves keep their own checks and their own way back: a system update that fails leaves STUMF exactly as he was, and a V3-only
change never rebuilds the system."""
from __future__ import annotations

import os
import shutil
import time
from pathlib import Path
from typing import Any, Dict, List

from . import boot, contract, health, osupdate, v3
from .common import INSTALL, LIB, RUN, VAR, Stop, charger, good_time_for_heavy_work, history, memory, note, only_one, read_json, run, settings, visitor, write_json

STATE = VAR / "manager.json"
SRC = VAR / "src.git"
OS_REPO = "https://github.com/sodaro-coder/STUMF-OS.git"
WEEK = 7 * 86400


def deployment() -> Dict[str, Any]:
    return read_json(LIB / "deployment.json", {}) or {}


def fetch_layer(commit: str) -> Path:
    """The STUMF OS files at exactly the commit the tested pair names. git checks every object against its hash, and the commit has to be
    part of the published main branch, so nothing unreviewed gets in."""
    if not commit or not all(c in "0123456789abcdef" for c in commit) or len(commit) != 40:
        raise Stop("The pair doesn't name a STUMF OS version.")
    if not SRC.is_dir():
        run("git", "init", "-q", "--bare", SRC)
    url = (read_json(INSTALL, {}) or {}).get("os_repo") or OS_REPO
    r = run("git", "-C", SRC, "fetch", "-q", "--no-tags", url, "+refs/heads/main:refs/heads/main", timeout=900, env={"GIT_TERMINAL_PROMPT": "0", **v3.token_env()})
    if r.returncode and run("git", "-C", SRC, "cat-file", "-e", commit).returncode:
        raise Stop("STUMF OS's files couldn't be downloaded.")
    if run("git", "-C", SRC, "merge-base", "--is-ancestor", commit, "main").returncode:
        raise Stop("The STUMF OS version the pair names isn't a published one, so it isn't used.")
    out = VAR / "layer"
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(mode=0o700)
    p = run("sh", "-c", 'git -C "$1" archive "$2" | tar -x -C "$3"', "sh", SRC, commit, out)
    if p.returncode:
        raise Stop("STUMF OS's files couldn't be unpacked.")
    return out


def newer(commit: str) -> bool:
    """Is the STUMF OS the pair names newer than the one that runs? A fresh install can be ahead of the pair, and that isn't taken back."""
    have = str(deployment().get("commit") or "")
    return not have or run("git", "-C", SRC, "merge-base", "--is-ancestor", commit, have).returncode != 0


def went_back(layer: str) -> str:
    """Has this PC tried exactly this layer already and gone back? Then it isn't built every night to fail again. The button still does it."""
    try:
        with boot.disk() as d:
            L = [x for x in d.state()["systems"].values() if x.get("state") == "failed" and layer and x.get("layer") == layer]
    except Stop:
        return ""
    return f"this version was tried here and went back ({L[-1].get('why') or 'no reason written'}) It waits for the next one, or for Update now." if L else ""


def plan(look: bool = True) -> Dict[str, Any]:
    """What would change, without changing anything."""
    s, now = settings(), time.time()
    st = v3.look() if look else (read_json(v3.STATE, {}) or {})
    d = deployment()
    pair = st.get("pair") or {}
    want = str((pair.get("os") or {}).get("commit") or "")
    osl = osupdate.last_look()
    if look and now - float(osl.get("t") or 0) > 20 * 3600:
        osl = osupdate.look()
    last_os = max([float(e["t"]) for e in history(400, ["os"]) if e.get("ok") and "is ready" in e["title"]] or [float(d.get("built") or 0)])
    fits = st.get("fits") or {}
    layer = bool(want and want != d.get("commit"))
    held = bool(st.get("latest") and st["latest"] in (st.get("held") or []))
    sec = osl.get("security") or []
    return {"v3": bool(st.get("behind")) and not held and bool(fits.get("ok")), "v3_waits_for_os": bool(st.get("behind")) and bool(fits.get("needs_os")), "v3_breaks": fits.get("breaks") or [],
            "v3_held": held, "behind": st.get("behind") or 0, "incoming": st.get("incoming") or [], "layer": want if layer else "", "pair": pair.get("pair", ""),
            "packages": osl.get("count") or 0, "security": sec, "fedora": bool(osl.get("count")) and (bool(sec) or now - last_os > WEEK),
            "error": st.get("error") or osl.get("error") or "", "channel": s["channel"]}


def status() -> Dict[str, Any]:
    """Everything the Update Center shows, from files and local answers only. No network, no waiting."""
    d, st, osl, m = deployment(), read_json(v3.STATE, {}) or {}, osupdate.last_look(), read_json(STATE, {}) or {}
    try:
        with boot.disk() as k:
            env, systems, info = k.env(), k.systems(), k.state()["systems"]
            free = boot.free_space(k.top)
    except Stop:
        env, systems, info, free = {}, [], {}, boot.free_space("/")
    return {"only": bool((read_json(INSTALL, {}) or {}).get("only")), "os": {"version": d.get("version", ""), "stumf_os": d.get("stumf_os", ""), "fedora": d.get("fedora", ""), "kernel": os.uname().release, "commit": d.get("commit", ""), "built": d.get("built")},
            "v3": v3.installed(), "latest": {k: st.get(k) for k in ("latest", "latest_when", "behind", "incoming", "dev_ahead", "pair", "fits", "error", "t", "channel")},
            "synced": st.get("synced"), "fedora": {k: osl.get(k) for k in ("t", "count", "security", "error")}, "busy": m.get("busy") or "", "waits": m.get("waits") or "", "last_run": m.get("t"),
            "env": env, "systems": [{"version": v, "good": v == env.get("stumf_good"), "previous": v == env.get("stumf_prev"), "trial": v == env.get("stumf_try"), "running": v == boot.running(), **(info.get(v) or {})} for v in reversed(systems)],
            "restart": bool(env.get("stumf_try") and env.get("stumf_try") != boot.running()), "free": free, "settings": settings(), "history": history(60), "health": read_json(health.LAST, {})}


def say_waiting() -> None:
    """A mark the desktop's bar looks at: a new system waits for a restart."""
    try:
        with boot.disk() as k:
            e = k.env()
    except Stop:
        return
    f = RUN / "waiting"
    if e.get("stumf_try") and e["stumf_try"] != boot.running():
        f.write_text(e["stumf_try"])
        f.chmod(0o644)
    else:
        f.unlink(missing_ok=True)


def _busy(t: str) -> None:
    m = read_json(STATE, {}) or {}
    m.update(busy=t, t=int(time.time()))
    write_json(STATE, m)


def update(a: List[str]) -> int:
    """--auto: the timer's run, inside the owner's settings and the quiet hours. --now: he pressed the button. --look: only look."""
    if os.geteuid():
        print("Updates need the administrator. Use the Update Center, or put sudo in front.")
        return 1
    auto, only_os, only_v3 = "--auto" in a, "--os-only" in a, "--v3-only" in a
    s, bad = settings(), 0
    if (read_json(INSTALL, {}) or {}).get("live"):
        print("A system running from a USB stick doesn't update itself.")
        return 0
    with only_one("update"):
        _busy("Looking for updates")
        waits: List[str] = []
        try:
            if "--look" in a:
                osupdate.look()
            p = plan()
            if p["error"]:                           # GitHub or another git command was in the way for a moment
                time.sleep(8)
                p = plan()
            if p["error"]:
                waits.append(p["error"])
                bad = 0 if auto else 1
            if "--look" in a:
                return 0
            os_due = (bool(p["layer"]) or p["fedora"] or (not auto and p["packages"] > 0)) and not only_v3 and (s["auto_os"] or not auto)
            v3_due = p["v3"] and not only_os and (s["auto_v3"] or not auto)
            if v3_due:
                _busy("Updating STUMF V3")
                try:
                    v3.install(pressed=not auto)
                    health.notify("STUMF is up to date: " + "; ".join(p["incoming"][:2])[:180])
                except Stop as e:
                    bad = 1
                    print(e)
                    note("v3", "The STUMF V3 update didn't go in. He runs the version he had.", False, str(e))
                    if "wasn't well" in str(e):
                        health.notify("A STUMF update wasn't good, so the version before is back.")
            if os_due:
                w = good_time_for_heavy_work(s) if auto and not (p["v3_waits_for_os"] or p["security"]) else ""
                if auto and visitor() and charger() is False:
                    w = "The system update waits until the charger is in."
                w = w or ("The memory is nearly full." if memory()["available"] < 1500 else "")
                w = w or (went_back(p["layer"]) if auto else "")
                if w:
                    waits.append("The system update: " + w)
                else:
                    _busy("Building the next STUMF OS")
                    try:
                        src = fetch_layer(p["layer"]) if p["layer"] else None
                        if src and not newer(p["layer"]):
                            src, p["layer"] = None, ""
                        if src or p["fedora"] or p["packages"]:
                            v = osupdate.build(src, p["layer"], why=f"{p['packages']} Fedora packages" + (", a new STUMF OS layer" if src else ""), packages=True, v3=v3.path() if v3.installed().get("here") else None)
                            health.notify(f"STUMF OS {v} is ready. It's used the next time the PC restarts.")
                    except Stop as e:
                        bad = 1
                        print(e)
            if p["v3_waits_for_os"]:
                waits.append("STUMF V3 waits for the new STUMF OS, then updates by itself after the restart.")
            if p["v3_breaks"] and not p["v3_waits_for_os"]:
                waits.append("The newest STUMF V3 doesn't fit this STUMF OS yet: " + "; ".join(p["v3_breaks"][:2]))
            if not auto:
                for w in waits:
                    print(w)
        finally:
            write_json(STATE, {"busy": "", "waits": " ".join(waits), "t": int(time.time())})
            say_waiting()
    return bad


__all__ = ["plan", "status", "update", "contract"]
