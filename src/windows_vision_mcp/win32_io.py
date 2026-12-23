"""Pure Win32 ctypes desktop I/O: DPI-aware mouse, keyboard, clipboard, window, and screen capture.

Zero dependency on comtypes, uiautomation, or pyautogui.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes
import sys
import time
from typing import Any

import psutil
from PIL import Image as PILImage, ImageGrab


if sys.platform != "win32":
    raise RuntimeError("windows-vision-mcp only supports Microsoft Windows.")

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32
shcore = getattr(ctypes.windll, "shcore", None)


def enable_dpi_awareness() -> None:
    """Ensure 1:1 physical pixel alignment between screenshots and Win32 mouse coordinates."""
    try:
        # PROCESS_PER_MONITOR_DPI_AWARE = 2
        if shcore is not None:
            shcore.SetProcessDpiAwareness(2)
            return
    except Exception:
        pass
    try:
        user32.SetProcessDPIAware()
    except Exception:
        pass


enable_dpi_awareness()


# Win32 constants
_MOUSEEVENTF_LEFTDOWN = 0x0002
_MOUSEEVENTF_LEFTUP = 0x0004
_MOUSEEVENTF_RIGHTDOWN = 0x0008
_MOUSEEVENTF_RIGHTUP = 0x0010
_MOUSEEVENTF_MIDDLEDOWN = 0x0020
_MOUSEEVENTF_MIDDLEUP = 0x0040
_MOUSEEVENTF_WHEEL = 0x0800
_MOUSEEVENTF_HWHEEL = 0x1000

_KEYEVENTF_EXTENDEDKEY = 0x0001
_KEYEVENTF_KEYUP = 0x0002
_CF_UNICODETEXT = 13
_GMEM_MOVEABLE = 0x0002
_SW_RESTORE = 9

_VK_MAP: dict[str, int] = {
    "ctrl": 0x11,
    "control": 0x11,
    "shift": 0x10,
    "alt": 0x12,
    "win": 0x5B,
    "enter": 0x0D,
    "return": 0x0D,
    "esc": 0x1B,
    "escape": 0x1B,
    "tab": 0x09,
    "space": 0x20,
    "back": 0x08,
    "backspace": 0x08,
    "del": 0x2E,
    "delete": 0x2E,
    "home": 0x24,
    "end": 0x23,
    "pageup": 0x21,
    "pagedown": 0x22,
    "left": 0x25,
    "up": 0x26,
    "right": 0x27,
    "down": 0x28,
}
_EXTENDED_VKS = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2E, 0x5B}
_MODIFIER_VKS = {0x10, 0x11, 0x12, 0x5B}


def get_cursor_pos() -> tuple[int, int]:
    pt = ctypes.wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(pt))
    return (int(pt.x), int(pt.y))


def get_screenshot() -> PILImage.Image:
    """Capture the primary monitor as an RGB PIL Image in physical screen coordinates."""
    return ImageGrab.grab(all_screens=False).convert("RGB")


def get_foreground_info() -> dict[str, Any]:
    """Return foreground window handle, title, PID, and process executable name."""
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return {"hwnd": 0, "title": "", "pid": 0, "process": ""}

    length = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buf, length + 1)
    title = buf.value

    pid = ctypes.wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    proc_name = ""
    if pid.value:
        try:
            proc_name = psutil.Process(pid.value).name()
        except Exception:
            proc_name = ""

    return {"hwnd": int(hwnd), "title": title, "pid": int(pid.value), "process": proc_name}


def switch_window(name: str) -> tuple[bool, str]:
    """Bring the first visible window whose title or process name matches `name` to foreground."""
    needle = name.strip().lower()
    if not needle:
        return False, "Empty window query"

    candidates: list[tuple[int, str, str]] = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def _enum_cb(hwnd: int, _lparam: int) -> bool:
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        title = ""
        if length > 0:
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            title = buf.value
        pid = ctypes.wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        proc = ""
        if pid.value:
            try:
                proc = psutil.Process(pid.value).name()
            except Exception:
                proc = ""
        if needle in title.lower() or needle in proc.lower():
            candidates.append((int(hwnd), proc, title))
        return True

    user32.EnumWindows(_enum_cb, 0)
    if not candidates:
        return False, f"Window matching {name!r} not found"

    # Prefer windows with a non-empty title
    candidates.sort(key=lambda c: (0 if c[2] else 1))
    hwnd, proc, title = candidates[0]
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, _SW_RESTORE)
    # Brief Alt tap satisfies Windows foreground lock heuristics when switching from a console
    user32.keybd_event(0x12, 0, 0, 0)
    user32.keybd_event(0x12, 0, _KEYEVENTF_KEYUP, 0)
    user32.SetForegroundWindow(hwnd)
    user32.BringWindowToTop(hwnd)
    return True, f"Switched to {proc} ({title!r})"


def move_mouse(loc: tuple[int, int] | list[int]) -> None:
    user32.SetCursorPos(int(loc[0]), int(loc[1]))


def click_mouse(loc: tuple[int, int] | list[int], button: str = "left", clicks: int = 1) -> None:
    x, y = int(loc[0]), int(loc[1])
    user32.SetCursorPos(x, y)
    time.sleep(0.015)
    if clicks <= 0:
        return
    btn = button.lower()
    if btn == "left":
        down, up = _MOUSEEVENTF_LEFTDOWN, _MOUSEEVENTF_LEFTUP
    elif btn == "right":
        down, up = _MOUSEEVENTF_RIGHTDOWN, _MOUSEEVENTF_RIGHTUP
    elif btn == "middle":
        down, up = _MOUSEEVENTF_MIDDLEDOWN, _MOUSEEVENTF_MIDDLEUP
    else:
        raise ValueError(f"Unsupported mouse button: {button!r}")

    for i in range(clicks):
        user32.mouse_event(down, 0, 0, 0, 0)
        time.sleep(0.015)
        user32.mouse_event(up, 0, 0, 0, 0)
        if i < clicks - 1:
            time.sleep(0.06)


def drag_mouse(
    src: tuple[int, int] | list[int],
    dst: tuple[int, int] | list[int],
    duration: float = 0.2,
) -> None:
    sx, sy = int(src[0]), int(src[1])
    dx, dy = int(dst[0]), int(dst[1])
    steps = max(6, min(60, int(max(0.05, duration) / 0.012)))
    user32.SetCursorPos(sx, sy)
    time.sleep(0.03)
    user32.mouse_event(_MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    time.sleep(0.03)
    try:
        for i in range(1, steps + 1):
            t = i / float(steps)
            nx = int(round(sx + (dx - sx) * t))
            ny = int(round(sy + (dy - sy) * t))
            user32.SetCursorPos(nx, ny)
            time.sleep(max(0.005, duration / steps))
    finally:
        user32.mouse_event(_MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
        time.sleep(0.03)


def scroll_mouse(
    loc: tuple[int, int] | list[int] | None = None,
    direction: str = "down",
    wheel_times: int = 3,
    scroll_type: str = "vertical",
) -> None:
    if loc is not None:
        move_mouse(loc)
        time.sleep(0.02)
    delta = 120
    d = direction.lower()
    if scroll_type == "horizontal" or d in ("left", "right"):
        flag = _MOUSEEVENTF_HWHEEL
        amt = delta if d == "right" else -delta
    else:
        flag = _MOUSEEVENTF_WHEEL
        amt = delta if d == "up" else -delta
    for _ in range(max(1, int(wheel_times))):
        user32.mouse_event(flag, 0, 0, ctypes.c_int(amt).value, 0)
        time.sleep(0.02)


def _vk_from_name(name: str) -> int:
    k = name.strip().lower()
    if k in _VK_MAP:
        return _VK_MAP[k]
    if len(k) == 1:
        ch = k.upper()
        if "A" <= ch <= "Z" or "0" <= ch <= "9":
            return ord(ch)
    if k.startswith("f") and k[1:].isdigit():
        n = int(k[1:])
        if 1 <= n <= 24:
            return 0x6F + n
    raise ValueError(f"Unsupported key name: {name!r}")


def send_shortcut(keys_str: str, repeat: int = 1) -> None:
    """Press key combo with TRUE Win32 modifier hold (reliable for Shift+Right, Ctrl+A, Alt+N, etc.)."""
    parts = [p.strip() for p in keys_str.split("+") if p.strip()]
    vks = [_vk_from_name(p) for p in parts]
    mods = [vk for vk in vks if vk in _MODIFIER_VKS]
    mains = [vk for vk in vks if vk not in _MODIFIER_VKS]
    repeat = max(1, min(30, int(repeat)))

    for vk in mods:
        flags = _KEYEVENTF_EXTENDEDKEY if vk in _EXTENDED_VKS else 0
        user32.keybd_event(vk, 0, flags, 0)
    if mods:
        time.sleep(0.025)

    try:
        for _ in range(repeat):
            for vk in mains:
                flags = _KEYEVENTF_EXTENDEDKEY if vk in _EXTENDED_VKS else 0
                user32.keybd_event(vk, 0, flags, 0)
                time.sleep(0.015)
                user32.keybd_event(vk, 0, flags | _KEYEVENTF_KEYUP, 0)
                time.sleep(0.025)
    finally:
        for vk in reversed(mods):
            flags = _KEYEVENTF_EXTENDEDKEY if vk in _EXTENDED_VKS else 0
            user32.keybd_event(vk, 0, flags | _KEYEVENTF_KEYUP, 0)
        time.sleep(0.025)


def send_unicode_char(ch: str) -> None:
    """Type a single Unicode character directly via SendInput KEYEVENTF_UNICODE (triggers app hooks like '@')."""
    KEYEVENTF_UNICODE = 0x0004
    KEYEVENTF_KEYUP = 0x0002
    INPUT_KEYBOARD = 1

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [
            ("wVk", ctypes.wintypes.WORD),
            ("wScan", ctypes.wintypes.WORD),
            ("dwFlags", ctypes.wintypes.DWORD),
            ("time", ctypes.wintypes.DWORD),
            ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
        ]

    class _INPUT_UNION(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT), ("_pad", ctypes.c_byte * 32)]

    class INPUT(ctypes.Structure):
        _fields_ = [("type", ctypes.wintypes.DWORD), ("union", _INPUT_UNION)]

    extra = ctypes.c_ulong(0)
    code = ord(ch)
    inp_down = INPUT(type=INPUT_KEYBOARD)
    inp_down.union.ki = KEYBDINPUT(0, code, KEYEVENTF_UNICODE, 0, ctypes.pointer(extra))
    inp_up = INPUT(type=INPUT_KEYBOARD)
    inp_up.union.ki = KEYBDINPUT(0, code, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP, 0, ctypes.pointer(extra))
    arr = (INPUT * 2)(inp_down, inp_up)
    user32.SendInput(2, ctypes.byref(arr), ctypes.sizeof(INPUT))
    time.sleep(0.02)


def send_unicode_text(text: str) -> None:
    for ch in text:
        if ch == "\n":
            send_shortcut("enter")
        elif ch == "\t":
            send_shortcut("tab")
        else:
            send_unicode_char(ch)


def get_clipboard_text() -> str:
    """Read Unicode text from Windows clipboard safely."""
    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    user32.GetClipboardData.restype = ctypes.c_void_p

    for _ in range(5):
        if user32.OpenClipboard(0):
            try:
                handle = user32.GetClipboardData(_CF_UNICODETEXT)
                if not handle:
                    return ""
                ptr = kernel32.GlobalLock(handle)
                if not ptr:
                    return ""
                try:
                    return ctypes.wstring_at(ptr)
                finally:
                    kernel32.GlobalUnlock(handle)
            finally:
                user32.CloseClipboard()
        time.sleep(0.02)
    return ""


def set_clipboard_text(text: str) -> None:
    """Write Unicode text (CF_UNICODETEXT) to Windows clipboard safely."""
    kernel32.GlobalAlloc.argtypes = [ctypes.wintypes.UINT, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = ctypes.c_void_p
    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    user32.SetClipboardData.argtypes = [ctypes.wintypes.UINT, ctypes.c_void_p]
    user32.SetClipboardData.restype = ctypes.c_void_p

    data = text.encode("utf-16-le") + b"\x00\x00"
    for _ in range(5):
        if user32.OpenClipboard(0):
            try:
                user32.EmptyClipboard()
                hmem = kernel32.GlobalAlloc(_GMEM_MOVEABLE, len(data))
                if not hmem:
                    raise MemoryError("GlobalAlloc failed for clipboard")
                ptr = kernel32.GlobalLock(hmem)
                ctypes.memmove(ptr, data, len(data))
                kernel32.GlobalUnlock(hmem)
                user32.SetClipboardData(_CF_UNICODETEXT, hmem)
                return
            finally:
                user32.CloseClipboard()
        time.sleep(0.02)
    raise RuntimeError("Failed to open Windows clipboard")


def paste_unicode(text: str, restore_prior: bool = True) -> None:
    """IME-proof Unicode paste via CF_UNICODETEXT + Ctrl+V, optionally restoring prior clipboard."""
    prior = get_clipboard_text() if restore_prior else None
    set_clipboard_text(text)
    time.sleep(0.04)
    send_shortcut("ctrl+v")
    if restore_prior and prior is not None:
        time.sleep(0.04)
        try:
            set_clipboard_text(prior)
        except Exception:
            pass
