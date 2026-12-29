"""This PC in numbers, in the same words as stumfos/device.py's read(): no names of people, no serial numbers."""
from __future__ import annotations

import os
import re
import shutil
from typing import Any, Dict, List, Tuple

from . import win


def _processor() -> Tuple[str, float]:
    import winreg
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as k:
        name = str(winreg.QueryValueEx(k, "ProcessorNameString")[0])
        try:
            mhz = float(winreg.QueryValueEx(k, "~MHz")[0])
        except OSError:
            mhz = 0
    return name, mhz


def speed(name: str, mhz: float) -> float:
    """GHz. Windows tells the usual speed, which is lower than the highest one Linux tells, so it's a careful number."""
    said = re.search(r"@\s*([\d.]+)\s*GHz", name)
    g = max(mhz / 1000, float(said[1]) if said else 0)
    return round(g if .3 < g < 8 else 2.0, 2)


def graphics(L: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """What counts as a card with memory of its own: a chip inside the processor borrows the PC's, however much of it the maker set aside."""
    from stumfos.device import AMD_INSIDE
    out = []
    for g in L:
        maker, own = {0x1002: "AMD", 0x10de: "NVIDIA", 0x8086: "Intel"}.get(g["vendor"], ""), int(g["own_mb"])
        name = re.sub(r"\((R|TM|C)\)", "", g["name"], flags=re.I)
        name = re.sub(r"\s+", " ", name).strip() or "Simple graphics"
        shared = own < 1500 if maker == "NVIDIA" else own < 2500 or bool(AMD_INSIDE.search(name)) if maker == "AMD" else own < 3000 if maker == "Intel" else True
        out.append({"name": name, "maker": maker, "vram_mb": 0 if shared else own, "driver": "", "shared": shared})
    return sorted(out, key=lambda g: -g["vram_mb"])


def read(_root: Any = None) -> Dict[str, Any]:
    from stumfos.common import HOME
    try:
        name, mhz = _processor()
    except (OSError, ImportError):
        name, mhz = "Processor", 0
    try:
        gpus = graphics(win.cards())
    except (OSError, AttributeError):
        gpus = []
    try:
        chassis = win.smbios(win.firmware())["chassis"]
    except (OSError, AttributeError):
        chassis = 0
    c, t = win.cores()
    at = HOME
    while not at.exists() and at != at.parent:
        at = at.parent
    plug = win.charger()
    return {"cpu": re.sub(r"\s+", " ", re.sub(r"\((R|TM|C)\)|\bCPU\b|\bProcessor\b|\b\w+-Core\b|\d+th Gen |with Radeon.*|@.*", " ", name, flags=re.I)).strip() or "Processor", "cores": c, "threads": max(c, t, os.cpu_count() or 1),
            "ghz": speed(name, mhz), "flags": win.can(), "ram_mb": win.memory()["total"], "gpus": gpus, "disk_free_mb": shutil.disk_usage(at).free >> 20,
            "laptop": plug is not None or chassis in (8, 9, 10, 11, 14, 30, 31, 32), "ac": plug is not False}
