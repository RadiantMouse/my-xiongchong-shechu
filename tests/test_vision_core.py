"""Automated tests for windows-vision-mcp (vision primitives, safety guards, and MCP stdio)."""

from __future__ import annotations

import json
import subprocess
import sys

from PIL import Image, ImageDraw, ImageFont

from windows_vision_mcp import core, vision


def _make_synthetic_ui() -> Image.Image:
    """Create a clean beige card with text 'Save' and a red badge icon 20px to its right."""
    img = Image.new("RGB", (400, 140), (248, 232, 205))
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("arial.ttf", 32)
    except Exception:
        font = ImageFont.load_default()
    draw.text((80, 50), "Export", fill=(30, 30, 30), font=font)
    # Draw a red circle icon centered at (220, 66)
    draw.ellipse((202, 48, 238, 84), fill=(210, 40, 40))
    return img


def test_ocr_and_icon_centroid() -> None:
    img = _make_synthetic_ui()
    items = vision.run_ocr(img, origin_x=100, origin_y=200)
    hit = vision.find_text_match(items, "Export")
    assert hit is not None, f"Expected OCR to find 'Export', got {items}"
    # Shift anchor back into local image space for find_icon_blob_near
    local_bbox = [hit["bbox"][0] - 100, hit["bbox"][1] - 200, hit["bbox"][2] - 100, hit["bbox"][3] - 200]
    blob = vision.find_icon_blob_near(img, local_bbox, side="right", dist=95)
    assert blob is not None, "Expected OpenCV to detect the red icon right of 'Export'"
    cx, cy = blob["center"]
    assert abs(cx - 220) <= 6 and abs(cy - 66) <= 6, f"Icon centroid off: {blob}"


def test_pixel_diff() -> None:
    a = Image.new("RGB", (100, 100), (240, 240, 240))
    b = a.copy()
    ImageDraw.Draw(b).rectangle((20, 30, 39, 49), fill=(200, 30, 30))
    d = vision.compute_pixel_diff(a, b, origin_x=10, origin_y=5)
    assert abs(d["changed_pct"] - 4.0) < 0.05
    assert d["changed_bbox"] == [30, 35, 49, 54]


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
            p.stdin.write(json.dumps(obj) + "\n")
            p.stdin.flush()
            return json.loads(p.stdout.readline()) if "id" in obj else None

        init = call({
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "pytest", "version": "1.0"}},
        })
        assert init["result"]["serverInfo"]["name"] == "windows-vision-mcp"
        call({"jsonrpc": "2.0", "method": "notifications/initialized"})

        tools_resp = call({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
        names = [t["name"] for t in tools_resp["result"]["tools"]]
        assert names == ["Peek", "BatchAct"]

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
    test_pixel_diff()
    test_batch_act_safety_guards()
    test_mcp_stdio_handshake_and_zero_offload_peek()
    print("ALL 4 TESTS PASSED!")
