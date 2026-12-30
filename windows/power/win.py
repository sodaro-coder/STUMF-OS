"""What this program asks Windows for, and nothing else in here talks to Windows (tray.py draws the icon). Only documented calls that need no administrator,
through ctypes, except for one pair: NtSuspendProcess and NtResumeProcess, the way Resource Monitor's "Suspend process" goes too.

Everything can be imported on any system; a call on another one raises OSError. The tests put a made-up PC in the place of these functions."""
from __future__ import annotations

import ctypes as C
import os
import struct
from ctypes import wintypes as W
from typing import Any, Dict, List, Optional, Tuple

NO_WINDOW = 0x08000000                       # CREATE_NO_WINDOW
IDLE, NORMAL = 0x40, 0x20                   # priority classes
_dlls: Dict[str, Any] = {}


def dll(name: str) -> Any:
    if os.name != "nt":
        raise OSError("this isn't Windows")
    if name not in _dlls:
        _dlls[name] = C.WinDLL(name, use_last_error=True)          # type: ignore[attr-defined]
    return _dlls[name]


def f(lib: str, name: str, back: Any, *args: Any) -> Any:
    """One function with its real types, so that a 64-bit handle is never cut."""
    x = getattr(dll(lib), name)
    x.restype, x.argtypes = back, args
    return x


# ---- is somebody there -----------------------------------------------------------------------------------------------------------------------------
class _Last(C.Structure):
    _fields_ = [("size", W.UINT), ("tick", W.DWORD)]


def quiet() -> float:
    """Seconds since the last key, mouse or touch in this session. The clock behind it starts again every 49.7 days."""
    x = _Last(C.sizeof(_Last), 0)
    if not f("user32", "GetLastInputInfo", W.BOOL, C.c_void_p)(C.byref(x)):
        return 0.0
    return ((f("kernel32", "GetTickCount", W.DWORD)() - x.tick) & 0xffffffff) / 1000


def full_screen() -> bool:
    """A film, a game or a presentation fills the screen, by Windows' own word for "don't disturb now"."""
    n = C.c_int(0)
    return f("shell32", "SHQueryUserNotificationState", C.c_long, C.c_void_p)(C.byref(n)) == 0 and n.value in (2, 3, 4)


class _Session(C.Structure):
    _fields_ = [("id", W.DWORD), ("name", C.c_void_p), ("state", C.c_int)]


def another_person() -> bool:
    """Somebody else is signed in and at the PC, over "Switch user" or from afar. How long they've been quiet isn't told, so they count as being there."""
    p, n, me = C.c_void_p(), W.DWORD(), W.DWORD()
    f("kernel32", "ProcessIdToSessionId", W.BOOL, W.DWORD, C.c_void_p)(os.getpid(), C.byref(me))
    if not f("wtsapi32", "WTSEnumerateSessionsW", W.BOOL, W.HANDLE, W.DWORD, W.DWORD, C.c_void_p, C.c_void_p)(None, 0, 1, C.byref(p), C.byref(n)):
        return False
    try:
        return any(s.state == 0 and s.id != me.value for s in C.cast(p, C.POINTER(_Session))[:n.value])
    finally:
        f("wtsapi32", "WTSFreeMemory", None, C.c_void_p)(p)


class _Guid(C.Structure):
    _fields_ = [("a", W.DWORD), ("b", W.WORD), ("c", W.WORD), ("d", C.c_ubyte * 8)]


def guid(t: str) -> _Guid:
    import uuid
    return _Guid.from_buffer_copy(uuid.UUID(t).bytes_le)


def _call(p: Any, n: int, *types: Any) -> Any:
    """Method number n of a COM object."""
    at = C.cast(C.cast(p, C.POINTER(C.c_void_p))[0], C.POINTER(C.c_void_p))[n]            # type: ignore[index]
    m = C.WINFUNCTYPE(C.c_long, C.c_void_p, *types)(at)                                    # type: ignore[attr-defined]
    return lambda *a: m(p, *a)


def _let_go(p: Any) -> None:
    if p:
        _call(p, 2)()


class Sound:
    """Is anything heard right now? Asks the loudspeaker's own level meter, as the volume mixer does; it hears no words and keeps nothing. For one thread only."""

    def __init__(self) -> None:
        self.meter, self.since, self.heard = C.c_void_p(), 0.0, -1000.0
        f("ole32", "CoInitializeEx", C.c_long, C.c_void_p, W.DWORD)(None, 0)

    def _open(self) -> None:
        _let_go(self.meter)
        self.meter, a, d = C.c_void_p(), C.c_void_p(), C.c_void_p()
        make = f("ole32", "CoCreateInstance", C.c_long, C.c_void_p, C.c_void_p, W.DWORD, C.c_void_p, C.c_void_p)
        if make(C.byref(guid("BCDE0395-E52F-467C-8E3D-C4579291692E")), None, 1, C.byref(guid("A95664D2-9614-4F35-A746-DE8DB63617E6")), C.byref(a)) == 0:
            if _call(a, 4, C.c_int, C.c_int, C.c_void_p)(0, 1, C.byref(d)) == 0:
                _call(d, 3, C.c_void_p, W.DWORD, C.c_void_p, C.c_void_p)(C.byref(guid("C02216F6-8C67-4B5B-9D00-D008E73E0064")), 1, None, C.byref(self.meter))
        _let_go(d)
        _let_go(a)

    def on(self, now: float) -> bool:
        """Heard within the last 30 seconds: between two songs or two sentences it's silent for a moment."""
        if not self.meter or now - self.since > 60:               # another loudspeaker may be the usual one by now
            self.since = now
            self._open()
        x = C.c_float(0)
        if self.meter:
            if _call(self.meter, 3, C.c_void_p)(C.byref(x)):
                self.since = -1000.0                              # it was unplugged
            elif x.value > .0005:
                self.heard = now
        return now - self.heard < 30


# ---- can it work now -------------------------------------------------------------------------------------------------------------------------------
class _Power(C.Structure):
    _fields_ = [("line", C.c_ubyte), ("flag", C.c_ubyte), ("percent", C.c_ubyte), ("saver", C.c_ubyte), ("left", W.DWORD), ("full", W.DWORD)]


def charger() -> Optional[bool]:
    """Is the charger in? None on a PC without a battery."""
    x = _Power()
    if not f("kernel32", "GetSystemPowerStatus", W.BOOL, C.c_void_p)(C.byref(x)) or x.flag & 128:
        return None
    return x.line != 0


class _Memory(C.Structure):
    _fields_ = [("size", W.DWORD), ("load", W.DWORD), *((n, C.c_ulonglong) for n in ("total", "free", "all", "all_free", "v", "v_free", "x"))]


def memory() -> Dict[str, int]:
    x = _Memory(C.sizeof(_Memory))
    if not f("kernel32", "GlobalMemoryStatusEx", W.BOOL, C.c_void_p)(C.byref(x)):
        raise OSError("Windows doesn't say how much memory there is")
    return {"total": x.total >> 20, "available": x.free >> 20, "used": (x.total - x.free) >> 20}


class _Value(C.Structure):
    _fields_ = [("name", W.LPWSTR), ("status", W.DWORD), ("value", C.c_double)]


class Heat:
    """Windows tells a program without an administrator only what the PC's own thermal zones say. Many PCs have none; those protect themselves by working slower."""

    def __init__(self) -> None:
        self.q, self.c = W.HANDLE(), []           # type: ignore[var-annotated]
        try:
            if f("pdh", "PdhOpenQueryW", C.c_long, C.c_void_p, C.c_void_p, C.c_void_p)(None, None, C.byref(self.q)) == 0:
                for n in ("High Precision Temperature", "% Passive Limit"):
                    c = W.HANDLE()
                    if f("pdh", "PdhAddEnglishCounterW", C.c_long, W.HANDLE, W.LPCWSTR, C.c_void_p, C.c_void_p)(self.q, rf"\Thermal Zone Information(*)\{n}", None, C.byref(c)) == 0:
                        self.c.append(c)
        except (OSError, AttributeError):
            pass

    def _all(self, c: Any) -> List[float]:
        size, n = W.DWORD(0), W.DWORD(0)
        get = f("pdh", "PdhGetFormattedCounterArrayW", C.c_long, W.HANDLE, W.DWORD, C.c_void_p, C.c_void_p, C.c_void_p)
        get(c, 0x200, C.byref(size), C.byref(n), None)
        if not size.value:
            return []
        b = C.create_string_buffer(size.value)
        if get(c, 0x200, C.byref(size), C.byref(n), b):
            return []
        return [x.value for x in C.cast(b, C.POINTER(_Value))[:n.value] if x.status in (0, 1)]

    def __call__(self) -> Optional[float]:
        """Degrees of the hottest zone, 100 when Windows itself is already slowing the PC down because it's hot, None when nothing is told."""
        if len(self.c) < 2 or f("pdh", "PdhCollectQueryData", C.c_long, W.HANDLE)(self.q):
            return None
        return hottest(self._all(self.c[0]), self._all(self.c[1]))


def hottest(tenths: List[float], limits: List[float]) -> Optional[float]:
    if any(0 < x < 95 for x in limits):
        return 100.0
    t = [x / 10 - 273.15 for x in tenths]
    return max([x for x in t if 5 < x < 125], default=None)


# ---- the corner it works in ------------------------------------------------------------------------------------------------------------------------
class _Basic(C.Structure):
    _fields_ = [("process_time", C.c_longlong), ("job_time", C.c_longlong), ("flags", W.DWORD), ("low", C.c_size_t), ("high", C.c_size_t), ("active", W.DWORD), ("affinity", C.c_size_t),
                ("priority", W.DWORD), ("scheduling", W.DWORD)]


class _Limits(C.Structure):
    _fields_ = [("basic", _Basic), ("io", C.c_ulonglong * 6), ("process_memory", C.c_size_t), ("job_memory", C.c_size_t), ("peak_process", C.c_size_t), ("peak_job", C.c_size_t)]


class _Rate(C.Structure):
    _fields_ = [("flags", W.DWORD), ("low", W.WORD), ("high", W.WORD)]


class _Times(C.Structure):
    _fields_ = [("user", C.c_longlong), ("kernel", C.c_longlong), ("p_user", C.c_longlong), ("p_kernel", C.c_longlong), ("faults", W.DWORD), ("total", W.DWORD), ("active", W.DWORD), ("ended", W.DWORD)]


class _Pids(C.Structure):
    _fields_ = [("all", W.DWORD), ("n", W.DWORD), ("pid", C.c_size_t * 256)]


class _Held(C.Structure):
    _fields_ = [("size", W.DWORD), ("faults", W.DWORD), *((n, C.c_size_t) for n in ("peak", "now", "a", "b", "c", "d", "page", "page_peak", "private"))]


class _Throttle(C.Structure):
    _fields_ = [("version", W.ULONG), ("mask", W.ULONG), ("state", W.ULONG)]


class Job:
    """A Windows job object: everything started in it stays in it, shares one limit, and ends when this program ends, however that happens."""

    def __init__(self) -> None:
        self.h = f("kernel32", "CreateJobObjectW", W.HANDLE, C.c_void_p, W.LPCWSTR)(None, None)
        if not self.h:
            raise C.WinError(C.get_last_error())                   # type: ignore[attr-defined]
        self.limits(0, IDLE)

    def _set(self, what: int, x: Any) -> bool:
        return bool(f("kernel32", "SetInformationJobObject", W.BOOL, W.HANDLE, C.c_int, C.c_void_p, W.DWORD)(self.h, what, C.byref(x), C.sizeof(x)))

    def _get(self, what: int, x: Any) -> Any:
        f("kernel32", "QueryInformationJobObject", W.BOOL, W.HANDLE, C.c_int, C.c_void_p, W.DWORD, C.c_void_p)(self.h, what, C.byref(x), C.sizeof(x), None)
        return x

    def add(self, handle: int) -> bool:
        return bool(f("kernel32", "AssignProcessToJobObject", W.BOOL, W.HANDLE, W.HANDLE)(self.h, handle))

    def limits(self, memory_mb: int, priority: int) -> bool:
        """memory_mb: what its programs may hold together, 0 for no limit. The AI's own file isn't counted: Windows takes those pages back when it needs them."""
        x = _Limits()
        x.basic.flags = 0x2000 | 0x400 | 0x20 | (0x200 if memory_mb else 0)            # ends with us, no fault window, the priority, the memory
        x.basic.priority, x.job_memory = priority, memory_mb << 20
        return self._set(9, x)

    def rate(self, percent: int) -> bool:
        """At most this much of all processors together. 100 is no limit. (Windows can also promise a least share, but then it gave 44% instead of 30% while
        other programs wanted everything: measured. With the hard limit and the usual priority it gets its 30% then too.)"""
        if percent >= 100:
            return self._set(15, _Rate()) or self._set(15, _Rate(1 | 4, 10000 & 0xffff, 0))
        p = max(1, percent) * 100
        return self._set(15, _Rate(1 | 4, p, 0))

    def pids(self) -> List[int]:
        x = self._get(3, _Pids())
        return [int(p) for p in x.pid[:min(x.n, 256)]]

    def cpu(self) -> float:
        """Seconds of processor time used in it so far."""
        x = self._get(1, _Times())
        return (x.user + x.kernel) / 1e7

    def end(self) -> None:
        f("kernel32", "TerminateJobObject", W.BOOL, W.HANDLE, W.UINT)(self.h, 1)


def _open(pid: int, rights: int) -> int:
    return f("kernel32", "OpenProcess", W.HANDLE, W.DWORD, W.BOOL, W.DWORD)(rights, False, pid) or 0


def _close(h: int) -> None:
    if h:
        f("kernel32", "CloseHandle", W.BOOL, W.HANDLE)(h)


def held(pid: int) -> int:
    """MB of memory this program holds now, with the pages of its files."""
    h, x = _open(pid, 0x1000), _Held(C.sizeof(_Held))
    try:
        return x.now >> 20 if h and f("kernel32", "K32GetProcessMemoryInfo", W.BOOL, W.HANDLE, C.c_void_p, W.DWORD)(h, C.byref(x), C.sizeof(x)) else 0
    finally:
        _close(h)


def rest(pid: int, yes: bool) -> bool:
    """Lets a program of ours stand still, or go on."""
    h = _open(pid, 0x0800)
    try:
        return bool(h) and f("ntdll", "NtSuspendProcess" if yes else "NtResumeProcess", C.c_long, W.HANDLE)(h) >= 0
    finally:
        _close(h)


def gentle(pid: int, yes: bool) -> bool:
    """Windows' efficiency mode: on the processor's saving cores, slow and quiet. False: at full speed also without a window. Windows 10 before 1709 has no such thing."""
    h = _open(pid, 0x0200)
    try:
        x = _Throttle(1, 1, 1 if yes else 0)
        return bool(h) and bool(f("kernel32", "SetProcessInformation", W.BOOL, W.HANDLE, C.c_int, C.c_void_p, W.DWORD)(h, 4, C.byref(x), C.sizeof(x)))
    except AttributeError:
        return False
    finally:
        _close(h)


# ---- which PC this is ------------------------------------------------------------------------------------------------------------------------------
def firmware() -> bytes:
    """What the PC's firmware says about the PC (SMBIOS), as it is."""
    get = f("kernel32", "GetSystemFirmwareTable", W.UINT, W.DWORD, W.DWORD, C.c_void_p, W.DWORD)
    n = get(0x52534D42, 0, None, 0)
    b = C.create_string_buffer(n or 1)
    return b.raw[:n] if n and get(0x52534D42, 0, b, n) == n else b""


def smbios(raw: bytes) -> Dict[str, Any]:
    """{"uuid", "board", "chassis"} exactly as Linux shows them under /sys/class/dmi/id, so a PC is the same one in both. The first three parts of the
    number are stored turned around since SMBIOS 2.6; older firmware stores them as they are, and there Windows' own tools show another number than Linux."""
    out: Dict[str, Any] = {"uuid": "", "board": "", "chassis": 0}
    if len(raw) < 8:
        return out
    new, b, at = (raw[1], raw[2]) >= (2, 6), raw[8:8 + struct.unpack_from("<I", raw, 4)[0]], 0
    while at + 4 <= len(b):
        kind, size = b[at], b[at + 1]
        if size < 4:
            break
        d, end = b[at:at + size], b.find(b"\0\0", at + size)
        if end < 0:
            break
        L = [x.decode("latin-1").strip() for x in b[at + size:end].split(b"\0")]
        text = lambda n: L[n - 1] if 0 < n <= len(L) else ""                   # noqa: E731,B023
        if kind == 1 and size >= 0x18 and not out["uuid"]:
            u = d[8:24]
            if u not in (b"\0" * 16, b"\xff" * 16):
                import uuid
                out["uuid"] = str(uuid.UUID(bytes_le=u) if new else uuid.UUID(bytes=u))
        elif kind == 2 and size >= 8 and not out["board"]:
            out["board"] = text(d[7])
        elif kind == 3 and size >= 6 and not out["chassis"]:
            out["chassis"] = d[5] & 0x7f
        elif kind == 127:
            break
        at = end + 2
    return out


def cores() -> Tuple[int, int]:
    """-> (cores, threads), also with more than 64 of them."""
    n = W.DWORD(0)
    get = f("kernel32", "GetLogicalProcessorInformationEx", W.BOOL, C.c_int, C.c_void_p, C.c_void_p)
    get(0, None, C.byref(n))
    b, at, c = C.create_string_buffer(n.value or 1), 0, 0
    if n.value and get(0, b, C.byref(n)):
        while at + 8 <= n.value:
            c, at = c + 1, at + max(8, struct.unpack_from("<I", b, at + 4)[0])
    t = f("kernel32", "GetActiveProcessorCount", W.DWORD, W.WORD)(0xffff)
    return max(1, c or t), max(1, t)


def can() -> List[str]:
    """What the processor understands. Windows 10 says so for AVX and newer."""
    has = f("kernel32", "IsProcessorFeaturePresent", W.BOOL, W.DWORD)
    return [n for n, k in (("sse4_2", 38), ("avx", 39), ("avx2", 40), ("avx512", 41)) if has(k)]


class _Card(C.Structure):
    _fields_ = [("name", C.c_wchar * 128), ("vendor", W.UINT), ("device", W.UINT), ("sub", W.UINT), ("rev", W.UINT), ("own", C.c_size_t), ("system", C.c_size_t), ("shared", C.c_size_t),
                ("luid", C.c_longlong), ("flags", W.UINT)]


def cards() -> List[Dict[str, Any]]:
    """Every graphics chip Windows draws with: [{name, vendor, own_mb}]. Not the one made of software."""
    out: List[Dict[str, Any]] = []
    p, n = C.c_void_p(), 0
    if f("dxgi", "CreateDXGIFactory1", C.c_long, C.c_void_p, C.c_void_p)(C.byref(guid("770aae78-f26f-4dba-a829-253c83d1b387")), C.byref(p)):
        return out
    seen = set()
    while n < 16:
        a, d = C.c_void_p(), _Card()
        if _call(p, 12, W.UINT, C.c_void_p)(n, C.byref(a)):
            break
        if _call(a, 10, C.c_void_p)(C.byref(d)) == 0 and not d.flags & 2 and (d.vendor, d.device) != (0x1414, 0x8c) and d.luid not in seen:
            seen.add(d.luid)
            out.append({"name": d.name, "vendor": d.vendor, "own_mb": d.own >> 20})
        _let_go(a)
        n += 1
    _let_go(p)
    return out


# ---- the program itself ----------------------------------------------------------------------------------------------------------------------------
def alone(name: str) -> Optional[int]:
    """A mark that only one program on this PC can hold; it goes away with it. None: another one has it, maybe another person's."""
    h = f("kernel32", "CreateMutexW", W.HANDLE, C.c_void_p, W.BOOL, W.LPCWSTR)(None, True, "Global\\" + name)
    if h and C.get_last_error() == 183:                            # type: ignore[attr-defined]
        _close(h)
        return None
    return h or None


def event(name: str, make: bool = True) -> int:
    """A bell that another start of this program rings to ask this one to end."""
    if make:
        return f("kernel32", "CreateEventW", W.HANDLE, C.c_void_p, W.BOOL, W.BOOL, W.LPCWSTR)(None, True, False, "Local\\" + name) or 0
    return f("kernel32", "OpenEventW", W.HANDLE, W.DWORD, W.BOOL, W.LPCWSTR)(0x0002, False, "Local\\" + name) or 0


def ring(h: int) -> None:
    f("kernel32", "SetEvent", W.BOOL, W.HANDLE)(h)


def wait(h: int, seconds: float) -> bool:
    return f("kernel32", "WaitForSingleObject", W.DWORD, W.HANDLE, W.DWORD)(h, int(seconds * 1000)) == 0


def forgetful_key(name: str) -> Any:
    """A key of this person's in the registry that Windows keeps in memory only (REG_OPTION_VOLATILE)."""
    h = W.HANDLE()
    n = f("advapi32", "RegCreateKeyExW", C.c_long, C.c_size_t, W.LPCWSTR, W.DWORD, W.LPCWSTR, W.DWORD, W.DWORD, C.c_void_p, C.c_void_p, C.c_void_p)(0x80000001, name, 0, None, 1, 0xF003F, None, C.byref(h), None)
    if n:
        raise C.WinError(n)                                        # type: ignore[attr-defined]
    return h.value


def counted() -> bool:
    """Is this a connection somebody pays for by size, like a phone's hotspot? By Windows' own word for it."""
    p, n = C.c_void_p(), W.DWORD(0)
    f("ole32", "CoInitializeEx", C.c_long, C.c_void_p, W.DWORD)(None, 0)
    if f("ole32", "CoCreateInstance", C.c_long, C.c_void_p, C.c_void_p, W.DWORD, C.c_void_p, C.c_void_p)(C.byref(guid("DCB00C01-570F-4A9B-8D69-199FDBA5723B")), None, 23,
                                                                                                      C.byref(guid("DCB00008-570F-4A9B-8D69-199FDBA5723B")), C.byref(p)):
        return False
    try:
        return _call(p, 3, C.c_void_p, C.c_void_p)(C.byref(n), None) == 0 and bool(n.value & (2 | 4 | 0x40000))
    finally:
        _let_go(p)
