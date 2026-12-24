"""What STUMF V3 and STUMF OS promise each other. V3 carries `release/pair.json` (which STUMF OS it was tested with) and
`release/contract.json` (the addresses and answers STUMF OS uses, written from V3's own code). This file is the other side.

OS_API goes up when STUMF OS adds something V3 can use; OLDEST when it stops offering something. V3 names the lowest OS_API it needs."""
from __future__ import annotations

from typing import Any, Dict, List

OS_API = 1
OLDEST = 1

# what STUMF OS calls in V3, and the fields it reads from the answer
V3_USES: Dict[str, List[str]] = {
    "GET /api/auth/status": ["local"],
    "GET /api/health": ["ok", "version", "uptime"],
    "GET /api/updater": ["head", "branch", "target", "behind", "busy", "phase", "last", "error"],
    "POST /api/updater/check": ["behind", "head"],
    "POST /api/updater/apply": [],
    "GET /api/estop": [],
    "POST /api/estop": [],
    "GET /api/needs": ["counts", "items"],
    "GET /api/events": [],
}


def compare(theirs: Dict[str, Any], uses: Dict[str, List[str]] = V3_USES, api: int = OS_API) -> Dict[str, Any]:
    """V3's contract against ours -> {"ok", "breaks": [...], "needs_os": bool}. A break is something that would stop working."""
    if not isinstance(theirs, dict) or not isinstance(theirs.get("routes"), dict):
        return {"ok": False, "breaks": ["This STUMF V3 doesn't say what it offers, so it can't be checked."], "needs_os": False}
    routes, breaks = theirs["routes"], []
    for r, fields in uses.items():
        if r not in routes:
            breaks.append(f"{r} is gone")
            continue
        have = routes[r]
        if isinstance(have, list) and have:
            breaks += [f"{r} no longer answers with {f!r}" for f in fields if f not in have]
    need = theirs.get("needs_os_api")
    need = need if isinstance(need, int) else 1
    return {"ok": not breaks and OLDEST <= need <= api, "breaks": breaks, "needs_os": need > api, "needs_os_api": need, "os_api": api}
