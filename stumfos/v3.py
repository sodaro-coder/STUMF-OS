"""STUMF V3 on this PC: where he is, which version, and his updates.

V3 has his own updater (it merges GitHub's version with the changes he made himself, tests it, restarts and rolls back a build that
crashes). STUMF OS doesn't have a second one: it decides *when* and *which*, asks V3's updater to do it, makes an undo point first,
watches him afterwards for longer than V3 can watch himself, and takes the update back when he isn't well."""
from __future__ import annotations

import json
import os
import re
import tempfile
import time
import urllib.request
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from . import contract, health
from .common import INSTALL, VAR, Stop, note, only_one, read_json, redact, settings, write_json

STATE = VAR / "v3.json"
BRANCHES = {"stable": "stable", "experimental": "MAIN-BRANCH"}
WATCH_S = 300


def at_home(home: Path) -> Optional[Path]:
    """This laptop shows the owner's STUMF on his PC at home (home.py): his program, in the version he has there. None when it doesn't."""
    p = home / ".local/share/stumf-home"
    return p / "STUMF.v2" if (p / "on").exists() and (p / "STUMF.v2/stumf.py").is_file() else None


def path() -> Path:
    i = read_json(INSTALL, {}) or {}
    if i.get("live") or i.get("whole"):
        o = health.owner()
        p = at_home(Path(o.pw_dir) if o else Path.home())
        if p:
            return p
    if i.get("v3_dir"):
        return Path(i["v3_dir"])
    o = health.owner()
    home = Path(o.pw_dir) if o else Path.home()
    try:
        m = re.search(r"^WorkingDirectory=(.+)$", (home / ".config/systemd/user/stumf.service").read_text(), re.M)
        if m:
            return Path(m.group(1).strip().replace("%h", str(home)))
    except OSError:
        pass
    return home / "stumf/STUMF.v2"


def _token() -> str:
    o = health.owner()
    c = read_json(Path(o.pw_dir) / ".stumf/config.json", {}) if o else {}
    return re.sub(r"[^\w-]", "", str((c or {}).get("github_push_token") or (c or {}).get("github_token") or ""))


def token_env() -> Dict[str, str]:
    """STUMF's own GitHub access for a git command run by this program. In the environment, never on a command line or in a file."""
    tok = _token()
    if not tok:
        return {}
    import base64
    return {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "http.https://github.com/.extraheader",
            "GIT_CONFIG_VALUE_0": "AUTHORIZATION: basic " + base64.b64encode(f"x-access-token:{tok}".encode()).decode()}


def git(*a: str, timeout: float = 120) -> Any:
    """As the owner, with the GitHub access STUMF already has. The token never shows on a command line."""
    env = []
    o, tok = health.owner(), _token()
    r = health.as_owner("env", "GIT_TERMINAL_PROMPT=0", "GIT_ASKPASS=true", "git", "-C", str(path()), *a, timeout=timeout)
    if r.returncode and tok and a and a[0] in ("fetch", "ls-remote"):
        import base64
        with tempfile.NamedTemporaryFile("w", prefix="stumf-git-", delete=False) as f:
            f.write('[http "https://github.com/"]\n\textraheader = "AUTHORIZATION: basic ' + base64.b64encode(f"x-access-token:{tok}".encode()).decode() + '"\n')
            env = [f"GIT_CONFIG_GLOBAL={f.name}"]
        try:
            if o:
                os.chown(f.name, o.pw_uid, o.pw_gid)
            r = health.as_owner("env", "GIT_TERMINAL_PROMPT=0", "GIT_ASKPASS=true", *env, "git", "-C", str(path()), *a, timeout=timeout)
        finally:
            os.unlink(f.name)
    return r


def api(p: str, body: Optional[Dict[str, Any]] = None, timeout: float = 30) -> Dict[str, Any]:
    req = urllib.request.Request(f"http://127.0.0.1:{health.stumf_port()}{p}", method="POST" if body is not None else "GET",
                                 data=json.dumps(body).encode() if body is not None else None, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            d = json.loads(r.read())
            return d if isinstance(d, dict) else {"error": "a strange answer"}
    except Exception as e:
        return {"error": f"STUMF isn't answering ({type(e).__name__})."}


def installed() -> Dict[str, Any]:
    p = path()
    if not (p / "stumf.py").exists():
        return {"here": False}
    head = git("rev-parse", "HEAD").stdout.strip()
    when = git("log", "-1", "--format=%ct").stdout.strip()
    m = re.search(r'^VERSION = "([^"]+)"', (p / "stumf.py").read_text(encoding="utf-8", errors="replace"), re.M)
    pair = read_json(p / "release/pair.json", {}) or {}
    return {"here": True, "head": head, "version": m.group(1) if m else "", "when": int(when) if when.isdigit() else 0, "pair": pair.get("pair", ""), "running": isinstance(health.stumf_says(), dict)}


def follow(branch: str) -> None:
    """Tell V3 which branch this PC follows (his core/ospair.py), so he follows the same one when his own system isn't STUMF OS."""
    o = health.owner()
    if o is None:
        return
    f = Path(o.pw_dir) / ".stumf/os_pair.json"
    if (read_json(f, {}) or {}).get("branch") != branch and f.parent.is_dir():       # written as the owner, so a link in his folder can't point it elsewhere
        health.as_owner("sh", "-c", 'printf \'{"branch": "%s"}\\n\' "$1" >"$2.new" && mv -f "$2.new" "$2"', "sh", branch, str(f))


def look() -> Dict[str, Any]:
    """One small question to GitHub. Only when a branch moved is anything downloaded."""
    st = read_json(STATE, {}) or {}
    ch = settings()["channel"]
    if not (path() / ".git").exists():             # a laptop that shows the STUMF at home, or has none: his version is decided there, and names the STUMF OS that belongs to it
        f = path().parent / "version"
        st = {"t": int(time.time()), "error": "", "channel": ch, "behind": 0, "incoming": [], "dev_ahead": 0, "latest": f.read_text().strip() if f.is_file() else "", "pair": read_json(path() / "release/pair.json", {}) or {}, "fits": {"ok": True}, "home": True}
        write_json(STATE, st)
        return st
    follow(BRANCHES[ch])
    r = git("ls-remote", "origin", *[f"refs/heads/{b}" for b in BRANCHES.values()])
    if r.returncode:
        st.update(t=int(time.time()), error="GitHub didn't answer: " + redact(r.stderr.strip()[-200:]))
        write_json(STATE, st)
        return st
    heads = {ln.split("refs/heads/")[1]: ln.split()[0] for ln in r.stdout.splitlines() if "refs/heads/" in ln}
    st.update(t=int(time.time()), error="", heads=heads, channel=ch)
    want = heads.get(BRANCHES[ch], "")
    if want and st.get("seen") != want:
        f = git("fetch", "-q", "origin", *[f"+refs/heads/{b}:refs/remotes/origin/{b}" for b in heads], timeout=900)
        if f.returncode:
            st["error"] = "The update couldn't be downloaded: " + redact(f.stderr.strip()[-200:])
        else:
            st["seen"] = want
    ref = f"origin/{BRANCHES[ch]}"
    st["behind"] = int(git("rev-list", "--count", f"HEAD..{ref}").stdout.strip() or 0) if want else 0
    st["incoming"] = git("log", "--format=%s", "-12", f"HEAD..{ref}").stdout.splitlines() if st["behind"] else []
    st["dev_ahead"] = int(git("rev-list", "--count", f"origin/{BRANCHES['stable']}..origin/{BRANCHES['experimental']}").stdout.strip() or 0) if len(heads) == 2 else 0
    st["latest"] = want
    st["latest_when"] = int(git("log", "-1", "--format=%ct", ref).stdout.strip() or 0) if want else 0
    if want:
        st["pair"] = _json_at(ref, "release/pair.json")
        st["fits"] = contract.compare(_json_at(ref, "release/contract.json"))
    if not want:
        st["error"] = "There's no stable STUMF V3 release yet." if ch == "stable" else "The development version isn't there."
    write_json(STATE, st)
    return st


def _json_at(ref: str, f: str) -> Dict[str, Any]:
    r = git("show", f"{ref}:{f}")
    try:
        d = json.loads(r.stdout) if r.returncode == 0 else {}
        return d if isinstance(d, dict) else {}
    except ValueError:
        return {}


def well(wait: float = 420, steady: float = 40) -> str:
    """'' once STUMF has answered without a break for `steady` seconds; else what is wrong."""
    def unit() -> Tuple[int, str]:
        w = health.as_owner("systemctl", "--user", "show", "stumf", "-p", "NRestarts", "-p", "ActiveState", "--value").stdout.split()
        return next((int(x) for x in w if x.isdigit()), 0), next((x for x in w if not x.isdigit()), "")
    end, good, first_n = time.time() + wait, 0.0, unit()[0]
    while time.time() < end:
        n, state = unit()
        if n - first_n >= 4 or state == "failed":            # no need to wait for the end: he starts and stops
            return "He keeps stopping."
        if isinstance(health.stumf_says(), dict) and (health.stumf_says("/api/health", 20) or {}).get("ok"):
            good = good or time.time()
            if time.time() - good >= steady:
                return ""
        else:
            good = 0.0
        time.sleep(3)
    return "He doesn't answer steadily."


def took_back() -> str:
    """Why he took the last version back himself, from his own record."""
    o = health.owner()
    d = read_json(Path(o.pw_dir) / ".stumf/update_skips.json", {}) if o else {}
    L = [x for x in (d or {}).values() if isinstance(x, dict)]
    return redact(str(max(L, key=lambda x: float(x.get("t") or 0)).get("why") or ""))[:300] if L else ""


def install(force: bool = False, pressed: bool = False) -> str:
    """Have V3's own updater install the version of the chosen channel, then watch him. Returns the new head."""
    with only_one("v3"):
        st = look()
        if st.get("error"):
            raise Stop(st["error"])
        if not st["behind"]:
            return installed().get("head", "")
        fits = st.get("fits") or {}
        if not fits.get("ok"):
            raise Stop("That STUMF V3 needs a newer STUMF OS first." if fits.get("needs_os") else "That STUMF V3 doesn't fit this STUMF OS yet: " + "; ".join((fits.get("breaks") or [])[:3]))
        old = installed()["head"]
        if not (read_json(INSTALL, {}) or {}).get("live"):
            from . import snapshots
            if settings()["home_snapshots"]:
                snapshots.make("before-v3")
        if not isinstance(health.stumf_says(), dict):
            raise Stop("STUMF isn't running, so his updater can't work. Start him first, or use repair.")
        r = api("/api/updater/apply", {"force": force, "by": "os", "pressed": pressed}, 60)
        if r.get("error"):
            raise Stop("STUMF's updater refused: " + str(r["error"])[:300])
        end, went = time.time() + 5400, False
        while time.time() < end:
            time.sleep(5)
            now = git("rev-parse", "HEAD").stdout.strip()
            if went and now == old:               # it went in, and his own watch took it back before we saw him restart: not an hour of waiting for nothing
                raise Stop("The new STUMF went in and he went back to the one before by himself: " + (took_back() or "errors started right after it was installed") + ".")
            went = went or bool(now and now != old)
            u = api("/api/updater", timeout=15)
            if u.get("error") and "isn't answering" in str(u["error"]):
                if git("rev-parse", "HEAD").stdout.strip() != old:
                    break                                         # restarting into the new version, or it can't start: the watch below finds out
                continue
            if u.get("phase") == "failed":
                raise Stop("STUMF's updater kept the old version: " + str(u.get("error") or "its tests failed")[:300])
            if not u.get("busy") and git("rev-parse", "HEAD").stdout.strip() != old:
                break
        else:
            raise Stop("The update took longer than an hour and a half, so it's left to STUMF.")
        new = git("rev-parse", "HEAD").stdout.strip()
        write_json(VAR / "v3-undo.json", {"old": old, "new": new, "t": int(time.time())})
        why = well(wait=WATCH_S + 420, steady=WATCH_S)
        if why:
            undo(auto=True)
            raise Stop(f"The new STUMF wasn't well ({why}), so the one before is back.")
        if git("merge-base", "--is-ancestor", new, "HEAD").returncode:            # his own launcher went back while this watched
            raise Stop("The new STUMF couldn't start, so he went back to the one before by himself.")
        n = len(git("log", "--format=%h", f"{old}..{new}", "--no-merges").stdout.split())
        note("v3", f"STUMF V3 updated to {new[:8]} ({n} changes).", True, "\n".join(st.get("incoming") or []), old=old, new=new)
        st = read_json(STATE, {}) or {}
        st.update(synced=int(time.time()), behind=0)
        write_json(STATE, st)
        return new


def first(i: Dict[str, Any]) -> str:
    """After installing from the USB stick: STUMF as he was on the old Fedora becomes the released V3, with his own installer (full backup,
    own checks, own way back). '' when he answers afterwards, else why not."""
    follow(BRANCHES["stable"])
    for _ in range(40):                              # the network may come up a little later than this
        r = git("fetch", "-q", "origin", *[f"+refs/heads/{b}:refs/remotes/origin/{b}" for b in BRANCHES.values()], timeout=1800)
        if not r.returncode:
            break
        time.sleep(15)
    else:
        return "GitHub didn't answer: " + redact(r.stderr.strip()[-200:])
    f = git("show", "origin/stable:deploy/upgrade.py")
    o = health.owner()
    if f.returncode or not f.stdout or o is None:
        return "STUMF's own installer isn't in the released version."
    with tempfile.TemporaryDirectory(prefix="stumf-first-") as t:
        p = Path(t) / "upgrade.py"
        p.write_text(f.stdout)
        os.chmod(t, 0o755)
        r = health.as_owner("env", f"DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/{o.pw_uid}/bus", "python3", str(p), "--release", "stable", timeout=3 * 3600)
    if r.returncode:
        return redact((r.stdout + r.stderr).strip()[-400:])
    return well()


def undo(auto: bool = False) -> str:
    """The version before the last update. His own later changes stay in the history (branch before-undo-<time>)."""
    u = read_json(VAR / "v3-undo.json", {}) or {}
    old, now = u.get("old", ""), git("rev-parse", "HEAD").stdout.strip()
    if not old or git("cat-file", "-e", old + "^{commit}").returncode:
        raise Stop("There's no earlier STUMF V3 to go back to.")
    health.as_owner("systemctl", "--user", "stop", "stumf", timeout=120)
    git("branch", "-f", "before-undo-" + time.strftime("%Y%m%d-%H%M%S"), now)
    dirty = git("status", "--porcelain", "--untracked-files=no").stdout.strip()
    if dirty:
        git("stash", "push", "-m", "stumf-os-undo")
    r = git("reset", "--hard", old)
    o = health.owner()
    if o:
        f = Path(o.pw_dir) / ".stumf"
        (f / "pending_upgrade.json").unlink(missing_ok=True)
        skip = f / "skip_update.json"
        try:
            bad = git("rev-parse", f"origin/{BRANCHES[settings()['channel']]}").stdout.strip()
            skip.write_text(((skip.read_text() + "\n") if skip.exists() else "") + bad)
            os.chown(skip, o.pw_uid, o.pw_gid)
        except OSError:
            pass
    health.as_owner("systemctl", "--user", "reset-failed", "stumf")
    health.as_owner("systemctl", "--user", "start", "stumf", timeout=120)
    if r.returncode:
        raise Stop("The earlier version couldn't be put back: " + r.stderr.strip()[-200:])
    why = well(steady=10)
    note("v3", f"STUMF V3 went back to {old[:8]}" + (" by itself." if auto else "."), not why, why)
    st = read_json(STATE, {}) or {}
    st["held"] = (st.get("held") or []) + [now]
    write_json(STATE, st)
    return old


def try_with(root: Path) -> str:
    """Does this V3 run on that system? His own start test, in the new system's files, with an empty home and no network."""
    app, o = path(), health.owner()
    if not (app / "stumf.py").exists() or o is None:
        return ""
    from .unit import service
    r = service(["-p", f"RootDirectory={root}", "-p", "MountAPIVFS=yes", "-p", f"BindReadOnlyPaths={app}:/opt/v3", "-p", "PrivateNetwork=yes",
            "-p", "DynamicUser=yes", "-p", "PrivateTmp=yes", "-p", "MemoryMax=3G", "-p", "RuntimeMaxSec=1200", "-p", "WorkingDirectory=/tmp",
            "-p", "Environment=HOME=/tmp STUMF_HOME=/tmp/h STUMF_NO_OSS=1 STUMF_NO_SUDO=1 STUMF_NO_UPDATE=1 STUMF_TRIAL=1 PYTHONDONTWRITEBYTECODE=1"],
                ["/usr/bin/python3", "/opt/v3/stumf.py", "--selftest"], timeout=1300)
    return "" if r.returncode == 0 and "SELFTEST OK" in r.stdout + r.stderr else redact((r.stdout + r.stderr).strip()[-600:]) or f"code {r.returncode}"
