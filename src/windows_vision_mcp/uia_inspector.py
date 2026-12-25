"""Ultra-fast Windows UI Automation (UIA) active-window control tree extractor with hard 180ms cap.

Prevents Electron/canvas apps without accessibility trees from ever stalling the live loop.
"""

from __future__ import annotations

import collections
import threading
import time
from typing import Any

from windows_vision_mcp import win32_io


_INTERACTIVE_TYPES = {
    "ButtonControl",
    "EditControl",
    "TabItemControl",
    "MenuItemControl",
    "HyperlinkControl",
    "ListItemControl",
    "CheckBoxControl",
    "RadioButtonControl",
    "ComboBoxControl",
    "TreeItemControl",
    "SliderControl",
    "SplitButtonControl",
    "DataItemControl",
    "DocumentControl",
    "TextControl",
}

_SHORT_ROLE = {
    "ButtonControl": "Btn",
    "EditControl": "Input",
    "TabItemControl": "Tab",
    "MenuItemControl": "Menu",
    "HyperlinkControl": "Link",
    "ListItemControl": "Item",
    "CheckBoxControl": "Check",
    "RadioButtonControl": "Radio",
    "ComboBoxControl": "Select",
    "TreeItemControl": "Tree",
    "SliderControl": "Slider",
    "SplitButtonControl": "Btn",
    "DataItemControl": "Cell",
    "DocumentControl": "Doc",
    "TextControl": "Text",
}

_EMPTY_HWND_CACHE: dict[int, float] = {}
_EMPTY_LOCK = threading.Lock()


def _scan_uia_sync(fg: dict[str, Any], max_controls: int, max_depth: int, budget_ms: float) -> list[dict[str, Any]]:
    import uiautomation as auto  # type: ignore

    screen_w, screen_h = win32_io.get_screen_size()
    controls: list[dict[str, Any]] = []
    seen_rects: set[tuple[int, int, int, int, str]] = set()
    deadline = time.perf_counter() + (budget_ms / 1000.0)

    with auto.UIAutomationInitializerInThread():
        root = auto.ControlFromHandle(fg["hwnd"]) if fg.get("hwnd") else auto.GetForegroundControl()
        if root is None:
            return []

        queue: collections.deque[tuple[Any, int]] = collections.deque([(root, 0)])
        visited = 0
        while queue and len(controls) < max_controls and visited < 420:
            if time.perf_counter() > deadline:
                break
            ctrl, depth = queue.popleft()
            visited += 1
            try:
                ctype = ctrl.ControlTypeName
                rect = ctrl.BoundingRectangle
            except Exception:
                continue

            if rect is None:
                continue
            x1, y1, x2, y2 = int(rect.left), int(rect.top), int(rect.right), int(rect.bottom)
            w, h = x2 - x1, y2 - y1
            if depth > 0 and (w <= 2 or h <= 2 or x2 <= 0 or y2 <= 0 or x1 >= screen_w or y1 >= screen_h):
                continue

            if depth > 0 and ctype in _INTERACTIVE_TYPES and w <= screen_w * 0.92 and h <= screen_h * 0.85:
                try:
                    name = (ctrl.Name or "").strip()
                except Exception:
                    name = ""
                keep = bool(name) or ctype in ("EditControl", "ComboBoxControl", "SliderControl")
                if ctype == "TextControl" and (len(name) < 2 or len(name) > 48):
                    keep = False
                if keep:
                    cx = max(0, min(screen_w - 1, (x1 + x2) // 2))
                    cy = max(0, min(screen_h - 1, (y1 + y2) // 2))
                    sig = (cx // 8, cy // 8, w // 12, h // 12, name[:24])
                    if sig not in seen_rects:
                        seen_rects.add(sig)
                        controls.append(
                            {
                                "id": len(controls) + 1,
                                "role": _SHORT_ROLE.get(ctype, ctype.replace("Control", "")),
                                "name": name[:60],
                                "bbox": [max(0, x1), max(0, y1), min(screen_w, x2), min(screen_h, y2)],
                                "center": [cx, cy],
                            }
                        )

            if depth < max_depth and time.perf_counter() < deadline:
                try:
                    children = ctrl.GetChildren()
                except Exception:
                    children = []
                for ch in children[:50]:
                    queue.append((ch, depth + 1))

    controls.sort(key=lambda c: (c["bbox"][1] // 18, c["bbox"][0]))
    for idx, c in enumerate(controls, 1):
        c["id"] = idx
    return controls


def inspect_foreground_uia(
    *,
    hwnd: int | None = None,
    max_controls: int = 80,
    max_depth: int = 7,
    budget_ms: float = 160.0,
) -> dict[str, Any]:
    """Scan interactive controls in the target (or foreground) window with a strict non-blocking wall timeout."""
    t0 = time.perf_counter()
    fg = win32_io.get_foreground_info()
    if hwnd:
        fg = dict(fg)
        fg["hwnd"] = int(hwnd)
    target_hwnd = int(fg.get("hwnd", 0))

    with _EMPTY_LOCK:
        skip_until = _EMPTY_HWND_CACHE.get(target_hwnd, 0.0)
    if target_hwnd and time.perf_counter() < skip_until:
        return {
            "ok": True,
            "ms": round((time.perf_counter() - t0) * 1000, 1),
            "window": fg,
            "controls": [],
            "error": None,
        }

    result_box: dict[str, Any] = {}
    done_ev = threading.Event()

    def _worker() -> None:
        try:
            result_box["controls"] = _scan_uia_sync(fg, max_controls, max_depth, budget_ms)
        except Exception as exc:
            result_box["error"] = str(exc)
        finally:
            done_ev.set()

    # Daemon thread ensures a stalled COM/UIA call never hangs process exit
    t = threading.Thread(target=_worker, name="bear-uia", daemon=True)
    t.start()
    if not done_ev.wait(timeout=(budget_ms + 80.0) / 1000.0):
        if target_hwnd:
            with _EMPTY_LOCK:
                _EMPTY_HWND_CACHE[target_hwnd] = time.perf_counter() + 6.0
        return {
            "ok": True,
            "ms": round((time.perf_counter() - t0) * 1000, 1),
            "window": fg,
            "controls": [],
            "error": "uia_timeout_fallback",
        }
    if "error" in result_box:
        return {
            "ok": False,
            "ms": round((time.perf_counter() - t0) * 1000, 1),
            "window": fg,
            "controls": [],
            "error": result_box["error"],
        }
    controls = result_box.get("controls", [])

    if target_hwnd and not controls:
        with _EMPTY_LOCK:
            _EMPTY_HWND_CACHE[target_hwnd] = time.perf_counter() + 5.0

    return {
        "ok": True,
        "ms": round((time.perf_counter() - t0) * 1000, 1),
        "window": fg,
        "controls": controls,
        "error": None,
    }


def format_uia_lines(controls: list[dict[str, Any]], max_items: int = 55) -> str:
    if not controls:
        return "UIA: (canvas/custom app without native control tree — use visual coords or OCR)"
    lines = [f"UIA ({len(controls)} controls, exact screen coords):"]
    for c in controls[:max_items]:
        label = c["name"] or "(unnamed)"
        lines.append(f"  #{c['id']} [{c['role']}] {label!r} @{c['center']} bbox={c['bbox']}")
    if len(controls) > max_items:
        lines.append(f"  ... (+{len(controls) - max_items} more)")
    return "\n".join(lines)


def find_uia_control(controls: list[dict[str, Any]], query: str, index: int = 0) -> dict[str, Any] | None:
    q = query.strip()
    if not q:
        return None
    if q.startswith("#") and q[1:].isdigit():
        cid = int(q[1:])
        for c in controls:
            if c["id"] == cid:
                return c
        return None

    ql = q.lower()
    exact = [c for c in controls if c["name"].strip().lower() == ql]
    if exact:
        return exact[index] if 0 <= index < len(exact) else exact[0]
    contains = [c for c in controls if ql in c["name"].strip().lower()]
    if contains:
        return contains[index] if 0 <= index < len(contains) else contains[0]
    return None
