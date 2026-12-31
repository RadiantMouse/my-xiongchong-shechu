"""Core execution engine for Peek and BatchAct (designed for hot-reload and high safety)."""

from __future__ import annotations

import importlib
import os
import sys
import tempfile
import time
from typing import Any

from fastmcp.utilities.types import Image
from PIL import Image as PILImage

from windows_vision_mcp import vision, win32_io

if "crop" not in win32_io.get_screenshot.__code__.co_varnames:
    win32_io = importlib.reload(win32_io)
if "windows_vision_mcp.wechat_fast" in sys.modules:
    importlib.reload(sys.modules["windows_vision_mcp.wechat_fast"])


MAX_BATCH_STEPS = 8
DEFAULT_SAVE_PATH = os.path.join(tempfile.gettempdir(), "windows_vision_last.jpg")


def matches_expected_window(fg: dict[str, Any], expected: str | None) -> bool:
    if not expected:
        return True
    needle = expected.strip().lower()
    if not needle:
        return True
    haystack = f"{fg.get('title', '')} {fg.get('process', '')}".lower()
    return needle in haystack


def run_peek(
    *,
    crop: list[int] | None = None,
    max_width: int = 1280,
    quality: int = 78,
    grid: bool = False,
    ocr: bool = False,
    return_image: bool = True,
    save_path: str | None = None,
) -> list[Any]:
    t0 = time.perf_counter()
    fg = win32_io.get_foreground_info()
    cursor = win32_io.get_cursor_pos()
    screen_size = win32_io.get_screen_size()
    if crop and len(crop) == 4:
        x1 = max(0, min(screen_size[0] - 1, int(crop[0])))
        y1 = max(0, min(screen_size[1] - 1, int(crop[1])))
        x2 = max(x1 + 1, min(screen_size[0], int(crop[2])))
        y2 = max(y1 + 1, min(screen_size[1], int(crop[3])))
        crop_rect = [x1, y1, x2, y2]
        cropped = win32_io.get_screenshot(crop=crop_rect)
    else:
        cropped = win32_io.get_screenshot()
        crop_rect = [0, 0, cropped.size[0], cropped.size[1]]
        screen_size = cropped.size

    ocr_text = ""
    if ocr:
        ocr_items = vision.run_ocr(cropped, crop_rect[0], crop_rect[1])
        ocr_text = "\n" + vision.format_ocr_lines(ocr_items)

    jpeg_bytes, meta = vision.encode_jpeg(
        cropped, crop_rect, screen_size, max_width=max_width, quality=quality, grid=grid
    )
    saved_to = save_path or (DEFAULT_SAVE_PATH if not return_image else None)
    if saved_to:
        os.makedirs(os.path.dirname(os.path.abspath(saved_to)), exist_ok=True)
        with open(saved_to, "wb") as f:
            f.write(jpeg_bytes)

    dt_ms = (time.perf_counter() - t0) * 1000
    save_note = f" | Saved: {saved_to}" if saved_to else ""
    info = (
        f"Peek OK ({dt_ms:.0f}ms, {meta['bytes']/1024:.1f}KB JPEG) | "
        f"Window: {fg['process']} — {fg['title']!r} | Cursor: {cursor} | "
        f"Screen: {meta['screen_size']} | Crop: {meta['crop']} | "
        f"Image: {meta['image_size']} (scale={meta['coord_scale_to_screen']}){save_note}{ocr_text}"
    )
    if return_image:
        return [info, Image(data=jpeg_bytes, format="jpeg")]
    return [info]


def run_batch_act(
    *,
    steps: list[dict[str, Any]],
    expected_window: str | None = None,
    after_wait: float = 0.25,
    crop: list[int] | None = None,
    return_image: bool = False,
    max_width: int = 1280,
    quality: int = 78,
    grid: bool = False,
    ocr: bool = False,
    diff_check: bool = True,
    save_path: str | None = None,
) -> list[Any]:
    t0 = time.perf_counter()
    if not steps:
        return ["Error: steps must be a non-empty list of 1..8 actions."]
    if len(steps) > MAX_BATCH_STEPS:
        return [
            f"Blocked: BatchAct allows at most {MAX_BATCH_STEPS} steps per call "
            f"(got {len(steps)}). Split by visual checkpoints so actions stay visually grounded."
        ]

    before_crop_pil: PILImage.Image | None = None
    first_op = str(steps[0].get("op", "")).strip().lower()
    if diff_check and first_op != "switch_app":
        raw_before = win32_io.get_screenshot()
        before_crop_pil, _ = vision.crop_pil(raw_before, crop)

    log_lines: list[str] = []
    aborted = False

    for idx, step in enumerate(steps, 1):
        op = str(step.get("op", "")).strip().lower()

        if op != "switch_app":
            fg = win32_io.get_foreground_info()
            if not matches_expected_window(fg, expected_window):
                log_lines.append(
                    f"ABORT before step {idx}: foreground mismatch! "
                    f"expected={expected_window!r}, actual={fg['process']} ({fg['title']!r})"
                )
                aborted = True
                break

        try:
            if op == "switch_app":
                name = str(step["name"])
                ok, msg = win32_io.switch_window(name)
                time.sleep(float(step.get("wait", 0.25)))
                fg_now = win32_io.get_foreground_info()
                log_lines.append(f"{idx}. switch_app({name!r}) -> ok={ok} {fg_now['process']} ({msg})")
                if not ok and step.get("strict", False):
                    aborted = True
                    break
                if diff_check and before_crop_pil is None:
                    raw_before = win32_io.get_screenshot()
                    before_crop_pil, _ = vision.crop_pil(raw_before, crop)

            elif op == "click":
                loc = step["loc"]
                btn = str(step.get("button", "left"))
                clicks = int(step.get("clicks", 1))
                win32_io.click_mouse(loc, button=btn, clicks=clicks)
                swait = max(0.0, min(3.0, float(step.get("wait", 0.0))))
                if swait > 0:
                    time.sleep(swait)
                    log_lines.append(f"{idx}. click({loc}, {btn}x{clicks}, wait={swait:.2f}s)")
                else:
                    log_lines.append(f"{idx}. click({loc}, {btn}x{clicks})")

            elif op == "click_text":
                query = str(step["text"])
                scrop = step.get("crop", crop)
                offset = step.get("offset", [0, 0])
                clicks = int(step.get("clicks", 1))
                btn = str(step.get("button", "left"))
                index = int(step.get("index", 0))
                if scrop and len(scrop) == 4:
                    c_rect = [int(v) for v in scrop]
                    c_pil = win32_io.get_screenshot(crop=c_rect)
                else:
                    raw_now = win32_io.get_screenshot()
                    c_pil, c_rect = vision.crop_pil(raw_now, None)
                items = vision.run_ocr(c_pil, c_rect[0], c_rect[1])
                hit = vision.find_text_match(items, query, index=index)
                if not hit:
                    log_lines.append(f"ABORT step {idx}: click_text({query!r}) NOT FOUND on screen!")
                    aborted = True
                    break
                tx = hit["center"][0] + int(offset[0])
                ty = hit["center"][1] + int(offset[1])
                win32_io.click_mouse([tx, ty], button=btn, clicks=clicks)
                swait = max(0.0, min(3.0, float(step.get("wait", 0.0))))
                if swait > 0:
                    time.sleep(swait)
                log_lines.append(f"{idx}. click_text({query!r} -> {hit['text']!r} @ [{tx},{ty}], bbox={hit['bbox']})")

            elif op == "find_icon_near":
                query = str(step["text"])
                side = str(step.get("side", "right"))
                dist = int(step.get("dist", 95))
                scrop = step.get("crop", crop)
                index = int(step.get("index", 0))
                raw_now = win32_io.get_screenshot()
                c_pil, c_rect = vision.crop_pil(raw_now, scrop)
                items = vision.run_ocr(c_pil, c_rect[0], c_rect[1])
                hit = vision.find_text_match(items, query, index=index)
                if not hit:
                    log_lines.append(f"ABORT step {idx}: find_icon_near anchor {query!r} NOT FOUND!")
                    aborted = True
                    break
                blob = vision.find_icon_blob_near(raw_now, hit["bbox"], side=side, dist=dist)
                if not blob:
                    log_lines.append(f"ABORT step {idx}: no icon blob found {side} of {query!r} ({hit['bbox']})")
                    aborted = True
                    break
                ic = blob["center"]
                if step.get("nudge"):
                    spec = step["nudge"]
                    nkeys = str(spec[0]) if isinstance(spec, (list, tuple)) else str(spec)
                    nrep = int(spec[1]) if isinstance(spec, (list, tuple)) and len(spec) > 1 else 1
                    win32_io.click_mouse(ic, button="left", clicks=1)
                    time.sleep(0.08)
                    win32_io.send_shortcut(nkeys, repeat=nrep)
                    log_lines.append(f"{idx}. find_icon_near({query!r},{side}) -> click {ic} + {nkeys} x{nrep} (bbox={blob['bbox']})")
                elif step.get("drag"):
                    dx, dy = int(step["drag"][0]), int(step["drag"][1])
                    dst = [ic[0] + dx, ic[1] + dy]
                    win32_io.drag_mouse(ic, dst, duration=float(step.get("duration", 0.2)))
                    log_lines.append(f"{idx}. find_icon_near({query!r},{side}) -> drag {ic}->{dst} (bbox={blob['bbox']})")
                elif step.get("click", True):
                    win32_io.click_mouse(ic, button="left", clicks=int(step.get("clicks", 1)))
                    log_lines.append(f"{idx}. find_icon_near({query!r},{side}) -> click {ic} (bbox={blob['bbox']})")
                else:
                    log_lines.append(f"{idx}. find_icon_near({query!r},{side}) -> found {ic} (bbox={blob['bbox']})")

            elif op == "type":
                loc = step.get("loc")
                text = str(step.get("text", ""))
                clear = bool(step.get("clear", False))
                press_enter = bool(step.get("press_enter", False))
                paste = bool(step.get("paste", True))
                if loc is not None:
                    win32_io.click_mouse(loc, button="left", clicks=1)
                    time.sleep(0.06)
                if clear:
                    win32_io.send_shortcut("ctrl+a")
                    win32_io.send_shortcut("backspace")
                if text:
                    if paste:
                        win32_io.paste_unicode(text)
                    else:
                        win32_io.send_unicode_text(text)
                if press_enter:
                    win32_io.send_shortcut("enter")
                log_lines.append(f"{idx}. type({text!r}, loc={loc}, clear={clear}, enter={press_enter}, paste={paste})")

            elif op in ("shortcut", "key"):
                raw_keys = step.get("keys") or step.get("shortcut") or step.get("name") or ""
                keys = "+".join(str(k) for k in raw_keys) if isinstance(raw_keys, (list, tuple)) else str(raw_keys)
                repeat = int(step.get("repeat", 1))
                win32_io.send_shortcut(keys, repeat=repeat)
                swait = max(0.0, min(3.0, float(step.get("wait", 0.0))))
                if swait > 0:
                    time.sleep(swait)
                rep_s = f" x{repeat}" if repeat > 1 else ""
                log_lines.append(f"{idx}. shortcut({keys!r}{rep_s})")

            elif op == "move":
                loc = step["loc"]
                win32_io.move_mouse(loc)
                log_lines.append(f"{idx}. move({loc})")

            elif op == "drag":
                src = step.get("from") or step.get("from_loc")
                dst = step.get("to") or step.get("loc")
                dur = float(step.get("duration", 0.2))
                win32_io.drag_mouse(src, dst, duration=dur)
                log_lines.append(f"{idx}. drag({src}->{dst})")

            elif op == "drag_rel":
                src = step.get("loc")
                if src is None and step.get("text"):
                    raw_now = win32_io.get_screenshot()
                    c_pil, c_rect = vision.crop_pil(raw_now, step.get("crop", crop))
                    items = vision.run_ocr(c_pil, c_rect[0], c_rect[1])
                    hit = vision.find_text_match(items, str(step["text"]), index=int(step.get("index", 0)))
                    if not hit:
                        log_lines.append(f"ABORT step {idx}: drag_rel text {step['text']!r} NOT FOUND!")
                        aborted = True
                        break
                    src = hit["center"]
                dx, dy = int(step.get("dx", 0)), int(step.get("dy", 0))
                dst = [int(src[0]) + dx, int(src[1]) + dy]
                win32_io.drag_mouse(src, dst, duration=float(step.get("duration", 0.2)))
                log_lines.append(f"{idx}. drag_rel({src} -> {dst}, d=({dx},{dy}))")

            elif op == "scroll":
                loc = step.get("loc")
                direction = str(step.get("direction", "down"))
                wt = int(step.get("wheel_times", step.get("clicks", 3)))
                stype = str(step.get("type", "vertical"))
                win32_io.scroll_mouse(loc=loc, direction=direction, wheel_times=wt, scroll_type=stype)
                log_lines.append(f"{idx}. scroll({direction}x{wt}, loc={loc})")

            elif op == "wait":
                sec = max(0.0, min(5.0, float(step.get("sec", 0.2))))
                time.sleep(sec)
                log_lines.append(f"{idx}. wait({sec:.2f}s)")

            elif op == "clipboard_get":
                val = win32_io.get_clipboard_text()
                log_lines.append(f"{idx}. clipboard_get -> {val!r}")

            elif op == "clipboard_set":
                txt = str(step.get("text", ""))
                win32_io.set_clipboard_text(txt)
                log_lines.append(f"{idx}. clipboard_set({len(txt)} chars)")

            elif op == "ocr_scan":
                scrop = step.get("crop", crop)
                if scrop and len(scrop) == 4:
                    c_rect = [int(v) for v in scrop]
                    c_pil = win32_io.get_screenshot(crop=c_rect)
                else:
                    raw_now = win32_io.get_screenshot()
                    c_pil, c_rect = vision.crop_pil(raw_now, None)
                items = vision.run_ocr(c_pil, c_rect[0], c_rect[1])
                log_lines.append(f"{idx}. ocr_scan({c_rect}):\n" + vision.format_ocr_lines(items, max_items=30))

            else:
                log_lines.append(f"ABORT step {idx}: unknown op {op!r}")
                aborted = True
                break

            if idx < len(steps) and op not in ("wait", "clipboard_get", "clipboard_set", "ocr_scan"):
                time.sleep(0.05)

        except Exception as exc:
            log_lines.append(f"ERROR step {idx} ({op}): {exc}")
            aborted = True
            break

    wait_sec = max(0.0, min(5.0, float(after_wait)))
    if wait_sec > 0:
        time.sleep(wait_sec)

    fg_end = win32_io.get_foreground_info()
    cursor = win32_io.get_cursor_pos()
    status = "ABORTED" if aborted else "OK"

    need_after = return_image or ocr or diff_check or bool(save_path)
    diff_note = ""
    ocr_note = ""
    save_note = ""
    jpeg_bytes: bytes | None = None
    meta: dict[str, Any] = {}

    if need_after:
        raw_after = win32_io.get_screenshot()
        after_crop_pil, after_rect = vision.crop_pil(raw_after, crop)
        if diff_check and before_crop_pil is not None:
            d = vision.compute_pixel_diff(before_crop_pil, after_crop_pil, after_rect[0], after_rect[1])
            diff_note = f" | Diff: {d['changed_pct']}% bbox={d['changed_bbox']}"
        if ocr:
            ocr_items = vision.run_ocr(after_crop_pil, after_rect[0], after_rect[1])
            ocr_note = "\n" + vision.format_ocr_lines(ocr_items)
        if return_image or save_path:
            jpeg_bytes, meta = vision.encode_jpeg(
                after_crop_pil, after_rect, raw_after.size, max_width=max_width, quality=quality, grid=grid
            )
            target_save = save_path or (DEFAULT_SAVE_PATH if not return_image else None)
            if target_save:
                os.makedirs(os.path.dirname(os.path.abspath(target_save)), exist_ok=True)
                with open(target_save, "wb") as f:
                    f.write(jpeg_bytes)
                save_note = f" | Saved: {target_save}"

    dt_ms = (time.perf_counter() - t0) * 1000
    if return_image and jpeg_bytes is not None:
        header = (
            f"BatchAct {status} ({dt_ms:.0f}ms, {meta['bytes']/1024:.1f}KB JPEG) | "
            f"Window: {fg_end['process']} — {fg_end['title']!r} | Cursor: {cursor} | "
            f"Crop: {meta['crop']} | Image: {meta['image_size']} (scale={meta['coord_scale_to_screen']})"
            f"{diff_note}{save_note}\n" + "\n".join(log_lines) + ocr_note
        )
        return [header, Image(data=jpeg_bytes, format="jpeg")]

    header = (
        f"BatchAct {status} ({dt_ms:.0f}ms, text-only zero-offload) | "
        f"Window: {fg_end['process']} — {fg_end['title']!r} | Cursor: {cursor}"
        f"{diff_note}{save_note}\n" + "\n".join(log_lines) + ocr_note
    )
    return [header]
