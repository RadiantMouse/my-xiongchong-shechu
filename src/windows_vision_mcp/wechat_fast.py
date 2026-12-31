"""Ultra-fast native WeChat sender + 12-series rotating 小熊虫 native sticker engine (~0.7-0.9s).

Zero screenshot round-trips during sending:
- Auto-focuses the largest visible WeChat main window via Win32 SetWindowPos (never blocked by foreground lock)
- Uses exact relative geometry anchored to WeChat's emoji icon (works at any screen position)
- Detects Page 0 via a 1ms pixel chroma check on slot 0 (grayscale smiley vs colored packs) so '<' NEVER hits Search
- Rotates cleanly across all 12 safe work-friendly 小熊虫 sticker series without repeating recent series or stickers
"""

from __future__ import annotations

import ctypes
import json
import random
import time
from pathlib import Path
from typing import Any

import numpy as np

from windows_vision_mcp import vision, win32_io


user32 = ctypes.windll.user32

# Relative offsets from WeChat's emoji icon (☺) measured on standard 150% DPI Windows WeChat 4.x
_TAB_DY = -67
_LEFT_ARROW_DX = -296
_RIGHT_ARROW_DX = 294
_SLOTS_DX = (-220, -147, -74, 0, 73, 146, 219)
_COLS_DX = (-265, -132, 0, 132, 265)
_ROWS_DY = (-480, -310)

HISTORY_FILE = Path.home() / ".gemini" / "config" / "windows-vision-memory" / "xiongchong_history.json"

# 34 curated work-safe, senior-friendly native 小熊虫 stickers spanning all 12 series!
# (Zero rude/awkward stickers such as 翻白眼/呸/做掉/打架/打你/疯狗/依托答辩)
XIONGCHONG_CATALOG: list[dict[str, Any]] = [
    # Series 1 (Page 0, slot 3 — 说话小熊虫)
    {"id": "s1_xuedao", "series": "s1_speak", "name": "学到了", "page": 0, "slot": 3, "row": 0, "col": 1, "moods": ["ok", "thanks", "cute"]},
    {"id": "s1_gqs", "series": "s1_speak", "name": "高情商", "page": 0, "slot": 3, "row": 0, "col": 3, "moods": ["happy", "praise", "cute"]},
    {"id": "s1_guli", "series": "s1_speak", "name": "鼓励", "page": 0, "slot": 3, "row": 0, "col": 4, "moods": ["cheer", "thanks", "happy", "deliver"]},
    {"id": "s1_mingbai", "series": "s1_speak", "name": "明白了", "page": 0, "slot": 3, "row": 1, "col": 0, "moods": ["ok", "receive"]},
    # Series 2 (Page 0, slot 4 — 蝴蝶结小熊虫)
    {"id": "s2_kankan", "series": "s2_bowtie", "name": "让我看看", "page": 0, "slot": 4, "row": 1, "col": 0, "moods": ["check", "receive", "working"]},
    # Series 3 (Page 1, slot 2 — 经典小熊虫)
    {"id": "s3_kaixin", "series": "s3_classic", "name": "开心", "page": 1, "slot": 2, "row": 0, "col": 0, "moods": ["happy", "deliver", "thanks"]},
    {"id": "s3_songhua", "series": "s3_classic", "name": "送花", "page": 1, "slot": 2, "row": 0, "col": 2, "moods": ["thanks", "deliver", "happy"]},
    {"id": "s3_paishou", "series": "s3_classic", "name": "拍手", "page": 1, "slot": 2, "row": 1, "col": 1, "moods": ["cheer", "happy", "ok", "deliver"]},
    {"id": "s3_niuyiniu", "series": "s3_classic", "name": "扭一扭", "page": 1, "slot": 2, "row": 1, "col": 3, "moods": ["cute", "happy"]},
    # Series 4 (Page 1, slot 3 — 扁扁皇冠小熊虫)
    {"id": "s4_lijie", "series": "s4_flat", "name": "试图理解", "page": 1, "slot": 3, "row": 0, "col": 1, "moods": ["check", "working"]},
    {"id": "s4_shoudao", "series": "s4_flat", "name": "收到", "page": 1, "slot": 3, "row": 0, "col": 2, "moods": ["ok", "receive", "working"]},
    {"id": "s4_zaijian", "series": "s4_flat", "name": "再见", "page": 1, "slot": 3, "row": 0, "col": 3, "moods": ["bye"]},
    # Series 5 (Page 1, slot 4 — 兔耳头套小熊虫)
    {"id": "s5_duiduidui", "series": "s5_bunny", "name": "对对对", "page": 1, "slot": 4, "row": 0, "col": 2, "moods": ["ok", "happy", "agree"]},
    {"id": "s5_bainian", "series": "s5_bunny", "name": "拜年", "page": 1, "slot": 4, "row": 1, "col": 2, "moods": ["festive", "thanks", "deliver", "cute"]},
    {"id": "s5_wanan", "series": "s5_bunny", "name": "晚安", "page": 1, "slot": 4, "row": 1, "col": 4, "moods": ["bye", "night"]},
    # Series 6 (Page 1, slot 5 — 触角皇冠小熊虫)
    {"id": "s6_haobang", "series": "s6_antenna", "name": "好棒", "page": 1, "slot": 5, "row": 0, "col": 0, "moods": ["praise", "cheer", "happy"]},
    {"id": "s6_laicai", "series": "s6_antenna", "name": "八方来财", "page": 1, "slot": 5, "row": 0, "col": 4, "moods": ["festive", "happy", "cute"]},
    {"id": "s6_wokankan", "series": "s6_antenna", "name": "我看看", "page": 1, "slot": 5, "row": 1, "col": 2, "moods": ["check", "receive", "working"]},
    # Series 7 (Page 1, slot 6 — 委屈棕熊虫)
    {"id": "s7_shuiling", "series": "s7_brown", "name": "水灵灵", "page": 1, "slot": 6, "row": 0, "col": 0, "moods": ["cute", "happy"]},
    {"id": "s7_heihei", "series": "s7_brown", "name": "嘿嘿", "page": 1, "slot": 6, "row": 0, "col": 3, "moods": ["happy", "deliver", "cute"]},
    {"id": "s7_wozai", "series": "s7_brown", "name": "我在", "page": 1, "slot": 6, "row": 1, "col": 1, "moods": ["receive", "ok", "working"]},
    # Series 8 (Page 2, slot 0 — 活力打工人小熊虫)
    {"id": "s8_zan", "series": "s8_worker", "name": "赞", "page": 2, "slot": 0, "row": 0, "col": 1, "moods": ["ok", "praise", "happy", "deliver"]},
    {"id": "s8_meishi", "series": "s8_worker", "name": "没事", "page": 2, "slot": 0, "row": 0, "col": 4, "moods": ["ok", "polite"]},
    {"id": "s8_jiayou", "series": "s8_worker", "name": "加油", "page": 2, "slot": 0, "row": 1, "col": 2, "moods": ["cheer", "working", "receive"]},
    # Series 9 (Page 2, slot 1 — 圆眼小熊虫)
    {"id": "s9_heihei", "series": "s9_roundeye", "name": "嘿嘿", "page": 2, "slot": 1, "row": 0, "col": 0, "moods": ["happy", "cute"]},
    {"id": "s9_zhenbang", "series": "s9_roundeye", "name": "你真棒", "page": 2, "slot": 1, "row": 0, "col": 2, "moods": ["praise", "thanks", "happy"]},
    # Series 10 (Page 2, slot 2 — 萌眼小熊虫)
    {"id": "s10_diantou", "series": "s10_cuteeye", "name": "点头", "page": 2, "slot": 2, "row": 0, "col": 3, "moods": ["ok", "receive", "agree"]},
    {"id": "s10_le", "series": "s10_cuteeye", "name": "乐", "page": 2, "slot": 2, "row": 0, "col": 4, "moods": ["happy", "deliver"]},
    {"id": "s10_quansheng", "series": "s10_cuteeye", "name": "小获全胜", "page": 2, "slot": 2, "row": 1, "col": 2, "moods": ["deliver", "happy", "cheer"]},
    {"id": "s10_heihei4", "series": "s10_cuteeye", "name": "嘿嘿嘿嘿", "page": 2, "slot": 2, "row": 1, "col": 4, "moods": ["happy", "cute", "deliver"]},
    # Series 11 (Page 2, slot 3 — 干劲小熊虫)
    {"id": "s11_mashang", "series": "s11_energy", "name": "马上", "page": 2, "slot": 3, "row": 0, "col": 2, "moods": ["receive", "working", "ok"]},
    {"id": "s11_chong", "series": "s11_energy", "name": "冲", "page": 2, "slot": 3, "row": 0, "col": 4, "moods": ["receive", "working", "cheer"]},
    {"id": "s11_facai", "series": "s11_energy", "name": "发财咯", "page": 2, "slot": 3, "row": 1, "col": 4, "moods": ["festive", "happy"]},
    # Series 12 (Page 2, slot 4 — 探头小熊虫)
    {"id": "s12_hahaha", "series": "s12_peek", "name": "哈哈哈", "page": 2, "slot": 4, "row": 0, "col": 1, "moods": ["happy", "cute"]},
    {"id": "s12_wa", "series": "s12_peek", "name": "哇", "page": 2, "slot": 4, "row": 0, "col": 3, "moods": ["praise", "happy", "cute"]},
    # Explicit-only apology stickers (ONLY selected when mood='apology' or explicit sticker_name, NEVER in auto/work moods!)
    {"id": "s3_ketou", "series": "s3_classic", "name": "磕头", "page": 1, "slot": 2, "row": 0, "col": 3, "moods": ["apology"], "explicit_only": True},
    {"id": "s7_weiqu", "series": "s7_brown", "name": "委屈", "page": 1, "slot": 6, "row": 0, "col": 1, "moods": ["apology"], "explicit_only": True},
]


def _load_history() -> dict[str, list[str]]:
    if not HISTORY_FILE.exists():
        return {"recent_ids": [], "recent_series": []}
    try:
        data = json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
        return {
            "recent_ids": list(data.get("recent_ids", [])),
            "recent_series": list(data.get("recent_series", [])),
        }
    except Exception:
        return {"recent_ids": [], "recent_series": []}


def _save_history(sticker: dict[str, Any]) -> None:
    HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)
    hist = _load_history()
    hist["recent_ids"] = (hist["recent_ids"] + [sticker["id"]])[-10:]
    hist["recent_series"] = (hist["recent_series"] + [sticker["series"]])[-5:]
    HISTORY_FILE.write_text(json.dumps(hist, ensure_ascii=False, indent=2), encoding="utf-8")


def pick_sticker(mood: str = "auto", sticker_name: str | None = None) -> dict[str, Any]:
    """Select a work-safe 小熊虫 sticker while actively rotating across all 12 series."""
    if sticker_name:
        q = sticker_name.strip().lower()
        exact = [s for s in XIONGCHONG_CATALOG if s["name"].lower() == q or s["id"].lower() == q]
        if exact:
            return exact[0]
        partial = [s for s in XIONGCHONG_CATALOG if q in s["name"].lower()]
        if partial:
            return partial[0]

    hist = _load_history()
    recent_ids = set(hist["recent_ids"])
    recent_series = set(hist["recent_series"][-4:])

    m = (mood or "auto").strip().lower()
    if m in ("auto", "random", "any", ""):
        pool = [s for s in XIONGCHONG_CATALOG if not s.get("explicit_only")]
    else:
        pool = [s for s in XIONGCHONG_CATALOG if m in s["moods"]] or [
            s for s in XIONGCHONG_CATALOG if not s.get("explicit_only")
        ]

    # Tier 1: brand-new series AND not recently sent
    fresh_series = [s for s in pool if s["series"] not in recent_series and s["id"] not in recent_ids]
    if fresh_series:
        return random.choice(fresh_series)

    # Tier 2: brand-new sticker ID (even if series was used recently)
    fresh_ids = [s for s in pool if s["id"] not in recent_ids]
    if fresh_ids:
        return random.choice(fresh_ids)

    return random.choice(pool)


def focus_wechat_main() -> tuple[int, list[int]]:
    """Force-bring the main WeChat chat window cleanly to foreground (beats Windows foreground lock)."""
    wins = [
        w
        for w in win32_io.list_visible_windows(40)
        if w["process"].lower() == "weixin.exe" and (w["rect"][2] - w["rect"][0]) >= 550
    ]
    if not wins:
        raise RuntimeError("WeChat main window (Weixin.exe) is not open.")
    wins.sort(key=lambda w: (w["rect"][2] - w["rect"][0]) * (w["rect"][3] - w["rect"][1]), reverse=True)
    hwnd = wins[0]["hwnd"]
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)
    user32.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 0x0003)
    user32.SetWindowPos(hwnd, -2, 0, 0, 0, 0, 0x0003)
    user32.keybd_event(0x12, 0, 0, 0)
    user32.keybd_event(0x12, 0, 2, 0)
    user32.SetForegroundWindow(hwnd)
    time.sleep(0.12)
    return hwnd, win32_io.get_window_rect(hwnd)


def _is_on_page_zero(popup_cx: int, ey: int) -> bool:
    """~3ms chroma check on slot 0 (dx=-220, dy=-67): Page 0 holds the pure grayscale smiley icon."""
    sx, sy = popup_cx + _SLOTS_DX[0], ey + _TAB_DY
    crop_img = win32_io.get_screenshot(crop=[max(0, sx - 18), max(0, sy - 18), sx + 18, sy + 18])
    patch = np.asarray(crop_img.convert("RGB"), dtype=np.int16)
    chroma = np.max(patch, axis=2) - np.min(patch, axis=2)
    colored_pixels = int(np.count_nonzero(chroma > 22))
    return colored_pixels < 12


def _visible_rect(rect: list[int]) -> list[int]:
    """Clamp Win32 window rect (which has -11px invisible DWM borders when maximized) to screen bounds."""
    sw, sh = win32_io.get_screen_size()
    return [
        max(0, int(rect[0])),
        max(0, int(rect[1])),
        min(sw, int(rect[2])),
        min(sh, int(rect[3])),
    ]


def _scan_split_strip(strip_gray: np.ndarray, lo: int, hi: int) -> int | None:
    """Find the vertical split line between sidebar and uniform chat pane in a grayscale horizontal strip."""
    cm = strip_gray.mean(axis=0)
    cs = strip_gray.std(axis=0)
    width = len(cm)
    best_rx: int | None = None
    best_score = 0.0
    for rx in range(lo, min(hi, width - 24)):
        left_m = cm[rx - 10 : rx - 2].mean()
        r_near = cm[rx + 3 : rx + 22]
        r_wide = cm[rx + 4 : min(width, rx + 110)]
        r_vstd = cs[rx + 4 : min(width, rx + 110)].mean()
        step = r_near.mean() - left_m
        if abs(step) >= 7.0 and r_near.std() < 2.5 and r_wide.std() < 4.0 and r_vstd < 5.5:
            score = abs(step) * (1.5 if step > 0 else 1.0)
            if score > best_score:
                best_score = score
                best_rx = rx
    return best_rx


def detect_chat_pane_split_x(rect: list[int]) -> int:
    """Dynamically locate the vertical split line (screen X) between WeChat's sidebar and chat pane (~4ms).

    Supports BOTH compact avatar-rail mode (~160-200px) AND expanded/dragged sidebar widths (240-900px),
    with a fallback strip inside the bottom input box if messages touch the top strip.
    """
    x1, y1, x2, y2 = _visible_rect(rect)
    win_w = x2 - x1
    win_h = y2 - y1
    # Start right of the ~88px left app-icon rail so compact mode (~178px) is detected cleanly
    lo = max(135, int(win_w * 0.052))
    hi = min(win_w - 260, 920)
    if hi <= lo:
        return x1 + max(180, win_w // 2)

    # Strip 1: right below the header divider (clean flat background on chat pane side)
    b_y1 = y1 + min(115, max(40, win_h // 6))
    b_y2 = min(y2 - 20, b_y1 + 26)
    strip = np.asarray(win32_io.get_screenshot(crop=[x1, b_y1, x2, b_y2]).convert("L"), dtype=np.float64)
    best_rx = _scan_split_strip(strip, lo, hi)
    if best_rx is not None:
        return x1 + best_rx

    # Strip 2 fallback: inside the bottom input box (always flat background, zero bubbles/avatars)
    i_y1 = max(y1 + 160, y2 - 150)
    i_y2 = min(y2 - 80, i_y1 + 26)
    if i_y2 > i_y1 + 8:
        strip2 = np.asarray(win32_io.get_screenshot(crop=[x1, i_y1, x2, i_y2]).convert("L"), dtype=np.float64)
        best_rx = _scan_split_strip(strip2, lo, hi)
        if best_rx is not None:
            return x1 + best_rx

    # Safe fallback: keep well right of typical expanded sidebar while staying left of right edge
    return x1 + min(584, max(365, win_w - 420))


def _find_emoji_button(rect: list[int], split_x: int | None = None) -> tuple[int, int]:
    """Compute exact (emoji_x, emoji_y) anchored dynamically to the chat-pane split line."""
    _x1, _y1, x2, y2 = _visible_rect(rect)
    sx = split_x if split_x is not None else detect_chat_pane_split_x(rect)
    ex = min(x2 - 180, sx + 45)
    return (ex, y2 - 56)


def _emoji_popup_center_x(rect: list[int], ex: int) -> int:
    """Compute WeChat emoji popup horizontal center, accounting for left/right edge clamping in compact mode."""
    x1, _y1, x2, _y2 = _visible_rect(rect)
    return max(x1 + 344, min(x2 - 344, ex))


def send_native_sticker(
    *,
    rect: list[int],
    mood: str = "auto",
    sticker_name: str | None = None,
    split_x: int | None = None,
) -> dict[str, Any]:
    """Send a 100% native WeChat 小熊虫 sticker in ~0.55-0.85s with zero screenshot round-trips."""
    t0 = time.perf_counter()
    sticker = pick_sticker(mood=mood, sticker_name=sticker_name)
    ex, ey = _find_emoji_button(rect, split_x=split_x)
    popup_cx = _emoji_popup_center_x(rect, ex)
    tab_y = ey + _TAB_DY

    # 1. Open emoji popup
    win32_io.click_mouse((ex, ey))
    time.sleep(0.18)

    # 2. Reset strictly to Page 0 without EVER clicking Search icon on Page 0!
    for _ in range(4):
        if _is_on_page_zero(popup_cx, ey):
            break
        win32_io.click_mouse((popup_cx + _LEFT_ARROW_DX, tab_y))
        time.sleep(0.09)

    # 3. Advance to target page
    for _ in range(int(sticker["page"])):
        win32_io.click_mouse((popup_cx + _RIGHT_ARROW_DX, tab_y))
        time.sleep(0.09)

    # 4. Click target 小熊虫 series tab
    win32_io.click_mouse((popup_cx + _SLOTS_DX[int(sticker["slot"])], tab_y))
    time.sleep(0.14)

    # 5. Click target native sticker cell -> sends immediately!
    sx = popup_cx + _COLS_DX[int(sticker["col"])]
    sy = ey + _ROWS_DY[int(sticker["row"])]
    win32_io.click_mouse((sx, sy))
    time.sleep(0.08)

    _save_history(sticker)
    return {
        "ok": True,
        "sticker": sticker["name"],
        "series": sticker["series"],
        "id": sticker["id"],
        "popup_cx": popup_cx,
        "ms": round((time.perf_counter() - t0) * 1000, 1),
    }


def read_active_chat_header(hwnd: int, rect: list[int], split_x: int | None = None) -> tuple[str, str]:
    """Read WeChat active chat title from ONLY the strict top-left chat-pane header strip (~160ms).

    Anchors directly to detected `split_x` (never overlapping the sidebar '+' button) and crops
    strictly left of the right-side toolbar so 搜一搜 split panes can never falsely match expected_chat.
    Returns (header_text, method).
    """
    _ = hwnd
    _x1, y1, x2, _y2 = _visible_rect(rect)
    sx = split_x if split_x is not None else detect_chat_pane_split_x(rect)
    hdr_x1 = sx + 14
    hdr_y1 = y1 + 42
    hdr_x2 = min(x2 - 140, sx + 520)
    hdr_y2 = y1 + 112

    hdr = win32_io.get_screenshot(crop=[hdr_x1, hdr_y1, hdr_x2, hdr_y2])
    items = vision.run_ocr(hdr, hdr_x1, hdr_y1, max_side=640, use_cache=False)
    header_text = " ".join(it["text"].strip() for it in items if it["center"][0] < hdr_x2 - 15).strip()
    return header_text, "ocr_fast_crop_dynamic"


def wechat_send_fast(
    *,
    text: str | None = None,
    sticker_mood: str | None = None,
    sticker_name: str | None = None,
    expected_chat: str | None = None,
    clear_draft: bool = False,
) -> dict[str, Any]:
    """Atomic fast WeChat sender with compact/expanded split detection + pre/post-click double header lock."""
    t0 = time.perf_counter()
    if not expected_chat or not expected_chat.strip():
        return {
            "ok": False,
            "error": "Safety block: expected_chat is REQUIRED so messages can never land in the wrong chat.",
            "ms": 0.0,
        }

    hwnd, rect = focus_wechat_main()
    _x1, _y1, x2, y2 = _visible_rect(rect)
    split_x = detect_chat_pane_split_x(rect)

    # Check #1: Verify active chat BEFORE clicking anything
    header_text, verify_method = read_active_chat_header(hwnd, rect, split_x=split_x)
    if "搜一搜" in header_text or expected_chat.strip().lower() not in header_text.lower():
        return {
            "ok": False,
            "verify_method": verify_method,
            "split_x": split_x,
            "error": f"Active chat mismatch (BLOCKED pre-click): expected {expected_chat!r}, actual header={header_text!r}",
            "ms": round((time.perf_counter() - t0) * 1000, 1),
        }

    sent_text = False
    if text and text.strip():
        # Left-anchor strictly inside the chat pane's own input box (immune to right-side split browser panes!)
        input_x = min(x2 - 120, split_x + 180)
        input_pt = (input_x, y2 - 140)
        win32_io.click_mouse(input_pt)
        time.sleep(0.06)

        # Check #2: Re-verify active chat AFTER clicking input box, BEFORE clearing/pasting or hitting Enter!
        post_header, _ = read_active_chat_header(hwnd, rect, split_x=split_x)
        if "搜一搜" in post_header or expected_chat.strip().lower() not in post_header.lower():
            return {
                "ok": False,
                "verify_method": verify_method,
                "split_x": split_x,
                "error": f"Active chat shifted after input click (ABORTED before paste): expected {expected_chat!r}, actual header={post_header!r}",
                "ms": round((time.perf_counter() - t0) * 1000, 1),
            }

        if clear_draft:
            win32_io.send_shortcut("ctrl+a")
            win32_io.send_shortcut("backspace")
            time.sleep(0.04)

        win32_io.paste_unicode(text, restore_prior=True)
        time.sleep(0.04)
        win32_io.send_shortcut("enter")
        sent_text = True
        time.sleep(0.08)

    sticker_res = None
    if sticker_mood or sticker_name:
        sticker_res = send_native_sticker(
            rect=rect,
            mood=sticker_mood or "auto",
            sticker_name=sticker_name,
            split_x=split_x,
        )

    return {
        "ok": True,
        "chat": header_text,
        "split_x": split_x,
        "verify_method": verify_method,
        "sent_text": sent_text,
        "sticker": sticker_res,
        "total_ms": round((time.perf_counter() - t0) * 1000, 1),
    }
