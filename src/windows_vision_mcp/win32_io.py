"""Pure Win32 ctypes desktop I/O: DPI-aware mouse, keyboard, clipboard, window, and fast mss capture.

Upgraded for v1.5:
- Thread-local mss screen capture (~10-20ms on 2.5K screens, 5x faster than ImageGrab)
- Reliable Win32 TOPMOST->NOTOPMOST switch_window picking the largest visible main window
- Smooth ease-out visible cursor glide & true Win32 modifier-hold shortcuts
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes
import sys
import threading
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

_MSS_LOCAL = threading.local()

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


def get_screen_size() -> tuple[int, int]:
    """Return physical primary monitor (width, height) in <0.05ms."""
    return (int(user32.GetSystemMetrics(0)), int(user32.GetSystemMetrics(1)))


def get_cursor_pos() -> tuple[int, int]:
    pt = ctypes.wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(pt))
    return (int(pt.x), int(pt.y))


def get_screenshot(crop: list[int] | tuple[int, int, int, int] | None = None) -> PILImage.Image:
    """Capture the primary monitor (or only `crop=[x1,y1,x2,y2]`) as an RGB PIL Image via thread-local mss.

    Cropped grabs run in ~3-14ms vs ~100-140ms full-screen.
    """
    try:
        import mss  # type: ignore

        sct = getattr(_MSS_LOCAL, "sct", None)
        if sct is None:
            mss_cls = getattr(mss, "MSS", mss.mss)
            sct = mss_cls()
            _MSS_LOCAL.sct = sct
        mon = sct.monitors[1] if len(sct.monitors) > 1 else sct.monitors[0]
        if crop and len(crop) == 4:
            x1 = max(0, min(mon["width"] - 1, int(crop[0])))
            y1 = max(0, min(mon["height"] - 1, int(crop[1])))
            x2 = max(x1 + 1, min(mon["width"], int(crop[2])))
            y2 = max(y1 + 1, min(mon["height"], int(crop[3])))
            region = {
                "left": mon["left"] + x1,
                "top": mon["top"] + y1,
                "width": x2 - x1,
                "height": y2 - y1,
            }
            raw = sct.grab(region)
        else:
            raw = sct.grab(mon)
        return PILImage.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
    except Exception:
        img = ImageGrab.grab(all_screens=False).convert("RGB")
        if crop and len(crop) == 4:
            w, h = img.size
            x1 = max(0, min(w - 1, int(crop[0])))
            y1 = max(0, min(h - 1, int(crop[1])))
            x2 = max(x1 + 1, min(w, int(crop[2])))
            y2 = max(y1 + 1, min(h, int(crop[3])))
            return img.crop((x1, y1, x2, y2))
        return img


def get_window_rect(hwnd: int) -> list[int]:
    rect = ctypes.wintypes.RECT()
    if hwnd and user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return [int(rect.left), int(rect.top), int(rect.right), int(rect.bottom)]
    w, h = get_screen_size()
    return [0, 0, w, h]


def get_foreground_info() -> dict[str, Any]:
    """Return foreground window handle, title, PID, rect, and process executable name."""
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return {"hwnd": 0, "title": "", "pid": 0, "process": "", "rect": [0, 0, 0, 0]}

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

    return {
        "hwnd": int(hwnd),
        "title": title,
        "pid": int(pid.value),
        "process": proc_name,
        "rect": get_window_rect(int(hwnd)),
    }


def list_visible_windows(limit: int = 20) -> list[dict[str, Any]]:
    """Return a clean list of visible top-level desktop windows (excluding Bear-Bug overlays)."""
    results: list[dict[str, Any]] = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def _enum_cb(hwnd: int, _lparam: int) -> bool:
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value.strip()
        if not title or title.startswith("小熊虫社畜"):
            return True
        pid = ctypes.wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        proc = ""
        if pid.value:
            try:
                proc = psutil.Process(pid.value).name()
            except Exception:
                proc = ""
        results.append(
            {
                "hwnd": int(hwnd),
                "process": proc,
                "title": title[:80],
                "rect": get_window_rect(int(hwnd)),
            }
        )
        return True

    user32.EnumWindows(_enum_cb, 0)
    return results[:limit]


def switch_window(name: str, *, allow_alt: bool = True, maximize: bool = False) -> tuple[bool, str]:
    """Reliably bring the largest visible window matching `name` to foreground (beats Win11 foreground lock)."""
    needle = name.strip().lower()
    if not needle:
        return False, "Empty window query"

    aliases = {
        "微信": ["wechat", "weixin", "微信"],
        "weixin": ["weixin", "wechat", "微信"],
        "wechat": ["weixin", "wechat", "微信"],
        "浏览器": ["msedge", "chrome", "edge", "firefox"],
        "edge": ["msedge", "edge"],
        "chrome": ["chrome"],
        "可画": ["canva", "可画"],
        "canva": ["canva", "可画"],
        "剪映": ["jianying", "剪映"],
        "记事本": ["notepad", "记事本"],
        "文件管理器": ["explorer", "文件资源管理器"],
        "资源管理器": ["explorer", "文件资源管理器"],
        "网易云": ["cloudmusic", "网易云"],
        "设置": ["设置", "settings", "systemsettings"],
    }
    needles = aliases.get(needle, [needle])

    candidates: list[tuple[int, int, str, str]] = []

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
        low_title = title.lower()
        low_proc = proc.lower()
        if any(n in low_title or n in low_proc for n in needles):
            r = get_window_rect(int(hwnd))
            area = max(0, r[2] - r[0]) * max(0, r[3] - r[1])
            candidates.append((area, int(hwnd), proc, title))
        return True

    user32.EnumWindows(_enum_cb, 0)
    if not candidates:
        return False, f"Window matching {name!r} not found"

    # Prefer the largest visible window with a non-empty title (avoids tiny Electron/Weixin helper windows)
    candidates.sort(key=lambda c: (0 if c[3] else 1, -c[0]))
    _area, hwnd, proc, title = candidates[0]
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, _SW_RESTORE)
    elif maximize:
        user32.ShowWindow(hwnd, 3)  # SW_MAXIMIZE

    # Win32 TOPMOST -> NOTOPMOST bounce reliably raises the window above Antigravity / Chromium hosts
    _SWP_NOMOVE_NOSIZE = 0x0003
    user32.SetWindowPos(hwnd, -1, 0, 0, 0, 0, _SWP_NOMOVE_NOSIZE)
    user32.SetWindowPos(hwnd, -2, 0, 0, 0, 0, _SWP_NOMOVE_NOSIZE)
    if allow_alt:
        user32.keybd_event(0x12, 0, 0, 0)
        user32.keybd_event(0x12, 0, _KEYEVENTF_KEYUP, 0)
    user32.SetForegroundWindow(hwnd)
    user32.BringWindowToTop(hwnd)
    return True, f"Switched to {proc} ({title!r})"


def move_mouse(loc: tuple[int, int] | list[int], guard: Any = None) -> None:
    x, y = int(loc[0]), int(loc[1])
    if guard:
        guard.check_or_raise()
        guard.expect_cursor(x, y)
    user32.SetCursorPos(x, y)


def move_mouse_smooth(
    loc: tuple[int, int] | list[int],
    duration: float = 0.11,
    guard: Any = None,
) -> None:
    """Glide the cursor smoothly with ease-out curve so GUI actions are visibly transparent."""
    tx, ty = int(loc[0]), int(loc[1])
    sx, sy = get_cursor_pos()
    dist = ((tx - sx) ** 2 + (ty - sy) ** 2) ** 0.5
    if dist < 14 or duration <= 0.01:
        move_mouse((tx, ty), guard=guard)
        return

    steps = max(6, min(20, int(duration / 0.008)))
    sleep_dt = duration / steps
    for i in range(1, steps + 1):
        if guard:
            guard.check_or_raise(check_mouse=True)
        t = i / float(steps)
        # Cubic ease-out
        e = 1.0 - (1.0 - t) ** 3
        nx = int(round(sx + (tx - sx) * e))
        ny = int(round(sy + (ty - sy) * e))
        if guard:
            guard.expect_cursor(nx, ny)
        user32.SetCursorPos(nx, ny)
        time.sleep(sleep_dt)


def click_mouse(
    loc: tuple[int, int] | list[int],
    button: str = "left",
    clicks: int = 1,
    *,
    smooth: bool = False,
    guard: Any = None,
) -> None:
    x, y = int(loc[0]), int(loc[1])
    if smooth:
        move_mouse_smooth((x, y), duration=0.11, guard=guard)
    else:
        move_mouse((x, y), guard=guard)
    time.sleep(0.015)
    if clicks <= 0:
        return
    if guard:
        guard.check_or_raise(check_mouse=True)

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
        if guard:
            guard.check_or_raise(check_mouse=True)
        user32.mouse_event(down, 0, 0, 0, 0)
        time.sleep(0.015)
        user32.mouse_event(up, 0, 0, 0, 0)
        if i < clicks - 1:
            time.sleep(0.06)


def drag_mouse(
    src: tuple[int, int] | list[int],
    dst: tuple[int, int] | list[int],
    duration: float = 0.2,
    guard: Any = None,
) -> None:
    sx, sy = int(src[0]), int(src[1])
    dx, dy = int(dst[0]), int(dst[1])
    steps = max(6, min(60, int(max(0.05, duration) / 0.012)))
    move_mouse_smooth((sx, sy), duration=0.08, guard=guard)
    time.sleep(0.025)
    if guard:
        guard.check_or_raise(check_mouse=True)
    user32.mouse_event(_MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    time.sleep(0.025)
    try:
        for i in range(1, steps + 1):
            if guard:
                guard.check_or_raise(check_mouse=True)
            t = i / float(steps)
            nx = int(round(sx + (dx - sx) * t))
            ny = int(round(sy + (dy - sy) * t))
            if guard:
                guard.expect_cursor(nx, ny)
            user32.SetCursorPos(nx, ny)
            time.sleep(max(0.005, duration / steps))
    finally:
        user32.mouse_event(_MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
        time.sleep(0.025)


def scroll_mouse(
    loc: tuple[int, int] | list[int] | None = None,
    direction: str = "down",
    wheel_times: int = 3,
    scroll_type: str = "vertical",
    guard: Any = None,
) -> None:
    if loc is not None:
        move_mouse_smooth(loc, duration=0.08, guard=guard)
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
        if guard:
            guard.check_or_raise(check_mouse=False)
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


def send_shortcut(keys_str: str, repeat: int = 1, guard: Any = None) -> None:
    """Press key combo with TRUE Win32 modifier hold (reliable for Shift+Right, Ctrl+A, Alt+N, etc.)."""
    parts = [p.strip() for p in keys_str.split("+") if p.strip()]
    vks = [_vk_from_name(p) for p in parts]
    mods = [vk for vk in vks if vk in _MODIFIER_VKS]
    mains = [vk for vk in vks if vk not in _MODIFIER_VKS]
    repeat = max(1, min(30, int(repeat)))

    if guard:
        guard.check_or_raise(check_mouse=False)

    for vk in mods:
        flags = _KEYEVENTF_EXTENDEDKEY if vk in _EXTENDED_VKS else 0
        user32.keybd_event(vk, 0, flags, 0)
    if mods:
        time.sleep(0.025)

    try:
        for _ in range(repeat):
            if guard:
                guard.check_or_raise(check_mouse=False)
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


def send_unicode_text(text: str, guard: Any = None) -> None:
    for ch in text:
        if guard:
            guard.check_or_raise(check_mouse=False)
        if ch == "\n":
            send_shortcut("enter", guard=guard)
        elif ch == "\t":
            send_shortcut("tab", guard=guard)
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


def paste_unicode(text: str, restore_prior: bool = True, guard: Any = None) -> None:
    """IME-proof Unicode paste via CF_UNICODETEXT + Ctrl+V, optionally restoring prior clipboard."""
    if guard:
        guard.check_or_raise(check_mouse=False)
    prior = get_clipboard_text() if restore_prior else None
    set_clipboard_text(text)
    time.sleep(0.04)
    send_shortcut("ctrl+v", guard=guard)
    if restore_prior and prior is not None:
        time.sleep(0.04)
        try:
            set_clipboard_text(prior)
        except Exception:
            pass
