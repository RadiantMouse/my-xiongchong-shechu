"""Automated tests for windows-vision-mcp v1.6 (vision, patch snap, BatchAct guards, WeChatSend compact/split, CanvaExport, MCP)."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from windows_vision_mcp import canva_export, core, vision, wechat_fast


def _make_synthetic_ui() -> Image.Image:
    """Create a clean beige card with text 'Export' and a red badge icon 20px to its right."""
    img = Image.new("RGB", (400, 140), (248, 232, 205))
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("arial.ttf", 32)
    except Exception:
        font = ImageFont.load_default()
    draw.text((80, 50), "Export", fill=(30, 30, 30), font=font)
    draw.ellipse((202, 48, 238, 84), fill=(210, 40, 40))
    return img


def test_ocr_and_icon_centroid() -> None:
    img = _make_synthetic_ui()
    items = vision.run_ocr(img, origin_x=100, origin_y=200)
    hit = vision.find_text_match(items, "Export")
    assert hit is not None, f"Expected OCR to find 'Export', got {items}"
    local_bbox = [hit["bbox"][0] - 100, hit["bbox"][1] - 200, hit["bbox"][2] - 100, hit["bbox"][3] - 200]
    blob = vision.find_icon_blob_near(img, local_bbox, side="right", dist=95)
    assert blob is not None, "Expected OpenCV to detect the red icon right of 'Export'"
    cx, cy = blob["center"]
    assert abs(cx - 220) <= 6 and abs(cy - 66) <= 6, f"Icon centroid off: {blob}"


def test_local_patch_magnetic_snap() -> None:
    big = Image.new("RGB", (2560, 1600), (245, 245, 248))
    draw = ImageDraw.Draw(big)
    try:
        font = ImageFont.truetype("arial.ttf", 34)
    except Exception:
        font = ImageFont.load_default()
    draw.rectangle((1720, 290, 1920, 355), fill=(30, 120, 250))
    draw.text((1755, 305), "Submit", fill=(255, 255, 255), font=font)

    _ = vision.snap_target_near_patch(big, "Submit", 1850, 340)
    t0 = time.perf_counter()
    hit = vision.snap_target_near_patch(big, "Submit", 1850, 340)
    dt_ms = (time.perf_counter() - t0) * 1000
    assert hit is not None, "Local patch magnetic snap failed to find 'Submit'"
    cx, cy = hit["center"]
    assert 1740 <= cx <= 1900 and 295 <= cy <= 350, f"Snapped center out of button: {hit}"
    print(f"LOCAL_PATCH_SNAP_MS={dt_ms:.1f} center={hit['center']}")


def test_pixel_diff_and_live_frame() -> None:
    a = Image.new("RGB", (100, 100), (240, 240, 240))
    b = a.copy()
    ImageDraw.Draw(b).rectangle((20, 30, 39, 49), fill=(200, 30, 30))
    d = vision.compute_pixel_diff(a, b, origin_x=10, origin_y=5)
    assert abs(d["changed_pct"] - 4.0) < 0.05
    assert d["changed_bbox"] == [30, 35, 49, 54]

    jpg = vision.encode_live_frame(_make_synthetic_ui(), max_width=400, ruler_ticks=True)
    assert len(jpg) > 500 and jpg[:2] == b"\xff\xd8"


def test_batch_act_safety_guards() -> None:
    res_cap = core.run_batch_act(steps=[{"op": "wait", "sec": 0.01}] * 9, return_image=False, diff_check=False)
    assert "Blocked" in res_cap[0]

    res_fg = core.run_batch_act(
        steps=[{"op": "wait", "sec": 0.01}],
        expected_window="__NONEXISTENT_WINDOW_XYZ__",
        return_image=False,
        diff_check=False,
    )
    assert "ABORT" in res_fg[0]


def test_wechat_fast_rotation_and_safety() -> None:
    # 1. Missing or blank expected_chat MUST be blocked immediately without touching GUI
    res_none = wechat_fast.wechat_send_fast(text="hello", expected_chat=None)
    assert not res_none["ok"] and "Safety block" in res_none["error"]
    res_blank = wechat_fast.wechat_send_fast(text="hello", expected_chat="   ")
    assert not res_blank["ok"] and "Safety block" in res_blank["error"]

    # 2. Verify 12-series rotation and explicit_only protection using an isolated temp history file
    orig_hist = wechat_fast.HISTORY_FILE
    try:
        with tempfile.TemporaryDirectory() as td:
            wechat_fast.HISTORY_FILE = Path(td) / "xiongchong_history.json"
            picked_series: list[str] = []
            for mood in ("receive", "deliver", "ok", "happy", "auto"):
                s = wechat_fast.pick_sticker(mood=mood)
                assert not s.get("explicit_only"), f"explicit_only sticker leaked into mood={mood}: {s}"
                assert s["series"] not in picked_series[-4:], f"Repeated series too soon: {s['series']} in {picked_series}"
                wechat_fast._save_history(s)
                picked_series.append(s["series"])
            assert len(set(picked_series)) == 5, f"Expected 5 distinct series, got {picked_series}"

            # 3. Verify apology stickers are ONLY chosen when explicitly requested
            apology_pick = wechat_fast.pick_sticker(mood="apology")
            assert apology_pick["id"] in {"s3_ketou", "s7_weiqu"}
            exact_pick = wechat_fast.pick_sticker(sticker_name="磕头")
            assert exact_pick["id"] == "s3_ketou"
    finally:
        wechat_fast.HISTORY_FILE = orig_hist


def test_wechat_compact_and_expanded_split_geometry() -> None:
    import numpy as np

    # Compact sidebar (~178px) synthetic grayscale strip (26 x 2560)
    compact = np.full((26, 2560), 250.0, dtype=np.float64)
    compact[:, 0:88] = 209.0
    compact[:, 88:178] = 237.0
    sx_compact = wechat_fast._scan_split_strip(compact, lo=135, hi=920)
    assert sx_compact is not None and abs(sx_compact - 178) <= 3, f"Bad compact split_x: {sx_compact}"

    # Expanded sidebar (~580px) synthetic grayscale strip
    expanded = np.full((26, 2560), 250.0, dtype=np.float64)
    expanded[:, 0:88] = 209.0
    expanded[:, 88:580] = 235.0
    sx_expanded = wechat_fast._scan_split_strip(expanded, lo=135, hi=920)
    assert sx_expanded is not None and abs(sx_expanded - 580) <= 3, f"Bad expanded split_x: {sx_expanded}"

    # Emoji popup center clamping: compact mode clamps to x1+344; expanded stays centered on ex
    rect = [0, 0, 2560, 1528]
    assert wechat_fast._emoji_popup_center_x(rect, 223) == 344
    assert wechat_fast._emoji_popup_center_x(rect, 625) == 625
    assert wechat_fast._emoji_popup_center_x(rect, 2400) == 2560 - 344


def test_canva_stitch_png_zip() -> None:
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        zpath = root / "sample_export.zip"
        # Intentionally store pages out of order and include page 10 + mixed width
        specs = [
            ("2.png", (100, 50), (0, 200, 0)),
            ("10.png", (50, 30), (0, 0, 220)),  # Resizes to width=100 -> height=60
            ("1.png", (100, 40), (220, 0, 0)),
        ]
        with zipfile.ZipFile(zpath, "w") as zf:
            for fname, size, color in specs:
                p = root / f"src_{fname}"
                Image.new("RGB", size, color).save(p, format="PNG")
                zf.write(p, arcname=fname)

        out_png = root / "stitched.png"
        res = canva_export.stitch_png_zip(zpath, out_png, extract_dir=root / "pages")
        assert res["ok"], f"stitch_png_zip failed: {res}"
        assert res["pages"] == 3
        assert res["size"] == [100, 40 + 50 + 60], f"Unexpected stitched size: {res}"

        stitched = Image.open(out_png).convert("RGB")
        # Verify strict numeric vertical order: 1.png (red), 2.png (green), 10.png (blue)
        assert stitched.getpixel((50, 20))[0] > 200
        assert stitched.getpixel((50, 65))[1] > 180
        assert stitched.getpixel((50, 120))[2] > 200


def test_mcp_stdio_handshake_and_zero_offload_peek() -> None:
    p = subprocess.Popen(
        [sys.executable, "-m", "windows_vision_mcp.server"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
    )
    try:
        def call(obj):
            assert p.stdin is not None and p.stdout is not None
            p.stdin.write(json.dumps(obj) + "\n")
            p.stdin.flush()
            return json.loads(p.stdout.readline()) if "id" in obj else None

        init = call({
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "pytest", "version": "1.5"}},
        })
        assert init["result"]["serverInfo"]["name"] == "windows-vision-mcp"
        call({"jsonrpc": "2.0", "method": "notifications/initialized"})

        tools_resp = call({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
        names = [t["name"] for t in tools_resp["result"]["tools"]]
        assert names == ["Peek", "BatchAct", "WeChatSend", "CanvaExportLongscroll"], f"Unexpected MCP tools: {names}"

        peek_resp = call({
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "Peek", "arguments": {"crop": [0, 0, 400, 200], "ocr": True, "return_image": False}},
        })
        content = peek_resp["result"]["content"]
        assert len(content) == 1 and content[0]["type"] == "text", f"Expected text-only zero-offload, got {content}"
        assert "Peek OK" in content[0]["text"]
    finally:
        p.terminate()
        p.wait(timeout=5)


if __name__ == "__main__":
    test_ocr_and_icon_centroid()
    test_local_patch_magnetic_snap()
    test_pixel_diff_and_live_frame()
    test_batch_act_safety_guards()
    test_wechat_fast_rotation_and_safety()
    test_wechat_compact_and_expanded_split_geometry()
    test_canva_stitch_png_zip()
    test_mcp_stdio_handshake_and_zero_offload_peek()
    print("ALL 8 TESTS PASSED!")
