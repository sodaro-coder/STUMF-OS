"""The PC, as tools STUMF's own brain can use. He already speaks this protocol (MCP: one JSON message per line), so STUMF OS adds hands to
the one STUMF there is, not a second assistant. The tools do nothing by themselves that the command line can't; admin work goes through
the helper and its rules, whoever asks."""
from __future__ import annotations

import json
import subprocess
import sys
from typing import Any, Callable, Dict, List, Tuple

from .common import Stop

S = {"type": "string"}


def _status(**_: Any) -> Any:
    from .daemon import ask
    d = ask("status")
    if d.get("error"):
        raise Stop(d["error"])
    return d


def _apps(**_: Any) -> Any:
    from .apps import listing
    return listing()


def _open(name: str, target: str = "", **_: Any) -> str:
    from .apps import find, start
    a = find(name)
    if a is None:
        raise Stop(f"There's no app called {name!r}.")
    start(a, [target] if target else [])
    return f"Opened {a['name']}."


def _windows(**_: Any) -> Any:
    r = subprocess.run(["wlrctl", "toplevel", "list"], capture_output=True, text=True, timeout=10)
    if r.returncode and not r.stdout:
        raise Stop("No screen is on right now.")
    return [ln.strip() for ln in r.stdout.splitlines() if ln.strip()]


def _window(title: str, action: str = "focus", **_: Any) -> str:
    if action not in ("focus", "minimize", "maximize", "fullscreen", "close"):
        raise Stop("action is focus, minimize, maximize, fullscreen or close.")
    r = subprocess.run(["wlrctl", "toplevel", action, f"title:{title}"], capture_output=True, text=True, timeout=10)
    if r.returncode:
        raise Stop(f"No window is called {title!r}.")
    return "Done."


def _health(**_: Any) -> Any:
    from .health import look
    return look()


def _history(n: int = 20, **_: Any) -> Any:
    from .common import history
    return history(min(int(n), 200))


def _desk(show: str = "home", page: str = "", **_: Any) -> Any:
    from .desk import send
    d = send(show, **({"page": page} if page else {}))
    if d.get("error"):
        raise Stop(d["error"])
    return d


TOOLS: Dict[str, Tuple[str, Dict[str, Any], List[str], Callable[..., Any]]] = {
    "pc_status": ("How this PC is doing: STUMF OS version, processor, memory, heat, drive, network, updates waiting", {}, [], _status),
    "pc_health": ("Run every health check of STUMF OS now and say what's wrong", {}, [], _health),
    "pc_history": ("What changed on this PC lately: updates, undo points, admin jobs, problems", {"n": {"type": "integer"}}, [], _history),
    "pc_apps": ("Every app on this PC, with the name to open it by", {}, [], _apps),
    "pc_open": ("Open an app on the PC's screen, with an optional file or web address", {"name": S, "target": S}, ["name"], _open),
    "pc_windows": ("The windows open on the PC's screen", {}, [], _windows),
    "pc_window": ("Bring a window to the front, or minimize, maximize or close it", {"title": S, "action": S}, ["title"], _window),
    "pc_desktop": ("Show the Holosphere, or one of STUMF's own pages, on the PC's screen", {"show": S, "page": S}, [], _desk),
}


def answer(m: Dict[str, Any]) -> Any:
    k, p = m.get("method"), m.get("params") or {}
    if k == "initialize":
        return {"protocolVersion": p.get("protocolVersion") or "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": "stumf-os", "version": "1"}}
    if k == "ping":
        return {}
    if k == "tools/list":
        return {"tools": [{"name": n, "description": d, "inputSchema": {"type": "object", "properties": pr, "required": rq}} for n, (d, pr, rq, _f) in TOOLS.items()]}
    if k == "tools/call":
        t = TOOLS.get(str(p.get("name")))
        if t is None:
            return {"isError": True, "content": [{"type": "text", "text": f"There is no tool {p.get('name')!r}."}]}
        try:
            out = t[3](**{a: b for a, b in (p.get("arguments") or {}).items() if a in t[1]})
            return {"content": [{"type": "text", "text": out if isinstance(out, str) else json.dumps(out, ensure_ascii=False)}]}
        except Stop as e:
            why = str(e)
        except Exception as e:
            why = f"{type(e).__name__}: {e}"
        return {"isError": True, "content": [{"type": "text", "text": why}]}
    raise KeyError(k)


def main() -> int:
    for ln in sys.stdin:
        try:
            m = json.loads(ln)
        except ValueError:
            continue
        if not isinstance(m, dict) or "id" not in m:
            continue
        try:
            r: Dict[str, Any] = {"result": answer(m)}
        except KeyError:
            r = {"error": {"code": -32601, "message": f"unknown method {m.get('method')}"}}
        print(json.dumps({"jsonrpc": "2.0", "id": m["id"], **r}, ensure_ascii=False), flush=True)
    return 0
