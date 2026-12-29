"""The one sign on the screen: a small icon in the notification area. Windows puts a new one behind the arrow by itself, and there it stays unless somebody moves it.
Resting on it shows the state, a press opens its menu. No window, no balloon, no sound."""
from __future__ import annotations

import ctypes as C
from ctypes import wintypes as W
from typing import Any, Callable, List, Optional, Sequence, Tuple

from .win import f

WM_DESTROY, WM_CLOSE, WM_ENDSESSION, WM_TIMER, MINE = 0x02, 0x10, 0x16, 0x113, 0x8001
Item = Tuple[str, Any]                       # (words, what it does): "" is a line between, None is only to read, a list opens to the side


class _Icon(C.Structure):
    _fields_ = [("size", W.DWORD), ("window", W.HWND), ("id", W.UINT), ("flags", W.UINT), ("message", W.UINT), ("icon", W.HICON), ("tip", C.c_wchar * 128), ("state", W.DWORD), ("mask", W.DWORD),
                ("info", C.c_wchar * 256), ("version", W.UINT), ("title", C.c_wchar * 64), ("kind", W.DWORD), ("guid", C.c_ubyte * 16), ("balloon", W.HICON)]


class Tray:
    """run() stays until close(), which any thread may call. `menu` gives the items anew at every press, `tip` the line for resting on the icon."""

    def __init__(self, name: str, icon: str, tip: Callable[[], str], menu: Callable[[], Sequence[Item]], ended: Callable[[], None]):
        self.name, self.tip, self.menu, self.ended, self.acts = name, tip, menu, ended, []      # type: ignore[var-annotated]
        Proc = C.WINFUNCTYPE(C.c_ssize_t, W.HWND, W.UINT, C.c_size_t, C.c_ssize_t)               # type: ignore[attr-defined]

        class Class(C.Structure):
            _fields_ = [("style", W.UINT), ("proc", Proc), ("a", C.c_int), ("b", C.c_int), ("instance", W.HINSTANCE), ("icon", W.HICON), ("cursor", W.HANDLE), ("brush", W.HBRUSH), ("menu", W.LPCWSTR), ("name", W.LPCWSTR)]
        here = f("kernel32", "GetModuleHandleW", W.HMODULE, W.LPCWSTR)(None)
        self.proc = Proc(self._told)                                  # kept: Windows calls it for as long as the window lives
        try:
            f("user32", "SetProcessDpiAwarenessContext", W.BOOL, C.c_void_p)(-4)      # a sharp menu on a sharp screen
        except AttributeError:
            pass
        f("user32", "RegisterClassW", W.ATOM, C.c_void_p)(C.byref(Class(proc=self.proc, instance=here, name=name)))
        # never shown: it only gives the icon somebody to talk to, and hears when Windows signs out
        self.window = f("user32", "CreateWindowExW", W.HWND, W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD, C.c_int, C.c_int, C.c_int, C.c_int, W.HWND, W.HMENU, W.HINSTANCE, C.c_void_p)(
            0, name, name, 0, 0, 0, 0, 0, None, None, here, None)
        self.again = f("user32", "RegisterWindowMessageW", W.UINT, W.LPCWSTR)("TaskbarCreated")
        size = f("user32", "GetSystemMetrics", C.c_int, C.c_int)
        self.icon = f("user32", "LoadImageW", W.HANDLE, W.HINSTANCE, W.LPCWSTR, W.UINT, C.c_int, C.c_int, W.UINT)(None, icon, 1, size(49), size(50), 0x10)
        self.shown = ""
        self._icon(0)
        f("user32", "SetTimer", C.c_size_t, W.HWND, C.c_size_t, W.UINT, C.c_void_p)(self.window, 1, 2000, None)

    def _icon(self, what: int) -> bool:
        """0 puts it there, 1 changes its line, 2 takes it away."""
        self.shown = self.tip()[:127] if what < 2 else ""
        x = _Icon(size=C.sizeof(_Icon), window=self.window, id=1, flags=7 | 0x80, message=MINE, icon=self.icon, tip=self.shown)
        return bool(f("shell32", "Shell_NotifyIconW", W.BOOL, W.DWORD, C.c_void_p)(what, C.byref(x)))

    def _fill(self, items: Sequence[Item]) -> Any:
        m = f("user32", "CreatePopupMenu", W.HMENU)()
        add = f("user32", "AppendMenuW", W.BOOL, W.HMENU, W.UINT, C.c_size_t, W.LPCWSTR)
        for words, act in items:
            t = words.replace("&", "&&")
            if not words:
                add(m, 0x800, 0, None)
            elif isinstance(act, list):
                add(m, 0x10, self._fill(act), t)
            elif act is None:
                add(m, 0x2, 0, t)
            else:
                self.acts.append(act)
                add(m, 0, len(self.acts), t)
        return m

    def _open(self) -> None:
        self.acts = []
        m, p = self._fill(self.menu()), W.POINT()
        f("user32", "GetCursorPos", W.BOOL, C.c_void_p)(C.byref(p))
        f("user32", "SetForegroundWindow", W.BOOL, W.HWND)(self.window)         # else the menu stays open when somebody presses beside it
        n = f("user32", "TrackPopupMenu", W.BOOL, W.HMENU, W.UINT, C.c_int, C.c_int, C.c_int, W.HWND, C.c_void_p)(m, 0x100 | 0x20 | 0x2, p.x, p.y, 0, self.window, None)
        f("user32", "PostMessageW", W.BOOL, W.HWND, W.UINT, C.c_size_t, C.c_ssize_t)(self.window, 0, 0, 0)
        f("user32", "DestroyMenu", W.BOOL, W.HMENU)(m)
        if 0 < n <= len(self.acts):
            self.acts[n - 1]()
            self._icon(1)

    def _told(self, h: Any, what: int, a: int, b: int) -> int:
        try:
            if what == MINE and b & 0xffff in (0x202, 0x205):                    # either button, let go
                self._open()
                return 0
            if what == WM_TIMER and self.tip()[:127] != self.shown and not self._icon(1):
                self._icon(0)                                                    # the bar wasn't there yet at sign-in
            elif what == self.again:                                             # the bar was started anew
                self._icon(0)
            elif what == WM_ENDSESSION and a:
                self._icon(2)
                self.ended()
                return 0
            elif what == WM_CLOSE:
                f("user32", "DestroyWindow", W.BOOL, W.HWND)(h)
                return 0
            elif what == WM_DESTROY:
                self._icon(2)
                f("user32", "PostQuitMessage", None, C.c_int)(0)
                return 0
        except Exception:                                                        # noqa: BLE001 a fault in here must not take the whole helper with it
            pass
        return f("user32", "DefWindowProcW", C.c_ssize_t, W.HWND, W.UINT, C.c_size_t, C.c_ssize_t)(h, what, a, b)

    def run(self) -> None:
        m, get = W.MSG(), f("user32", "GetMessageW", C.c_int, C.c_void_p, W.HWND, W.UINT, W.UINT)
        while get(C.byref(m), None, 0, 0) > 0:
            f("user32", "TranslateMessage", W.BOOL, C.c_void_p)(C.byref(m))
            f("user32", "DispatchMessageW", C.c_ssize_t, C.c_void_p)(C.byref(m))

    def close(self) -> None:
        f("user32", "PostMessageW", W.BOOL, W.HWND, W.UINT, C.c_size_t, C.c_ssize_t)(self.window, WM_CLOSE, 0, 0)


def press(name: str, wait: Optional[float] = None) -> bool:
    """For the test on GitHub: the same message a press on the icon sends."""
    h = f("user32", "FindWindowW", W.HWND, W.LPCWSTR, W.LPCWSTR)(name, name)
    return bool(h) and bool(f("user32", "PostMessageW", W.BOOL, W.HWND, W.UINT, C.c_size_t, C.c_ssize_t)(h, MINE, 1, 0x205))


def items(d: dict, act: Callable[..., Callable[[], None]]) -> List[Item]:
    """The menu for a state (lend_core's mine()): what it does, then what can be done. act("pause", 1) gives what a press does."""
    out: List[Item] = [(d["short"], None), ("", None)]
    if d["paired"] and d["why"] == "paused":
        out.append(("Go on", act("resume")))
    elif d["paired"]:
        out += [("Pause for an hour", act("pause", 1)), ("Pause until the next start", act("pause", "start"))]
    return out + [("Stop and remove", [("Yes, take STUMF Power off this PC", act("remove"))])]
