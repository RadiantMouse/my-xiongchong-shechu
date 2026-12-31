"""FastMCP stdio server entrypoint for windows-vision-mcp 1.6 (with automatic hot-reload)."""

from __future__ import annotations

import asyncio
import importlib
import os
import sys
from typing import Any

from fastmcp import FastMCP
from mcp.types import ToolAnnotations

from windows_vision_mcp import core as _core, vision as _vision, win32_io as _win32


_HOT_RELOAD = os.getenv("WINDOWS_VISION_HOT_RELOAD", "1").strip().lower() not in {"0", "false", "off"}
_WIN32_PATH = os.path.abspath(_win32.__file__)
_CORE_PATH = os.path.abspath(_core.__file__)
_VISION_PATH = os.path.abspath(_vision.__file__)
_WIN32_MTIME = os.path.getmtime(_WIN32_PATH) if os.path.exists(_WIN32_PATH) else 0.0
_CORE_MTIME = os.path.getmtime(_CORE_PATH) if os.path.exists(_CORE_PATH) else 0.0
_VISION_MTIME = os.path.getmtime(_VISION_PATH) if os.path.exists(_VISION_PATH) else 0.0


def _get_core():
    global _win32, _core, _vision, _WIN32_MTIME, _CORE_MTIME, _VISION_MTIME
    if not _HOT_RELOAD:
        return _core
    try:
        w_mt = os.path.getmtime(_WIN32_PATH)
        v_mt = os.path.getmtime(_VISION_PATH)
        c_mt = os.path.getmtime(_CORE_PATH)
        if w_mt != _WIN32_MTIME:
            _win32 = importlib.reload(_win32)
            _WIN32_MTIME = w_mt
            _vision = importlib.reload(_vision)
            _VISION_MTIME = v_mt
            _core = importlib.reload(_core)
            _CORE_MTIME = c_mt
        elif v_mt != _VISION_MTIME:
            _vision = importlib.reload(_vision)
            _VISION_MTIME = v_mt
            _core = importlib.reload(_core)
            _CORE_MTIME = c_mt
        elif c_mt != _CORE_MTIME:
            _core = importlib.reload(_core)
            _CORE_MTIME = c_mt
    except Exception:
        pass
    return _core


def build_server() -> FastMCP:
    mcp = FastMCP(
        name="windows-vision-mcp",
        instructions=(
            "Zero-offload local visual Windows GUI automation server. "
            "Use Peek(ocr=True, return_image=False) for fast pure-text screen coordinates, "
            "BatchAct(steps=[...], expected_window=..., return_image=False) for 1..8 atomic "
            "OCR/icon-grounded actions with reliable foreground switching and pixel-diff verification, "
            "WeChatSend(...) for sub-second strict-verified WeChat replies with 12-series rotating native stickers, "
            "and CanvaExportLongscroll(...) for one-shot timestamped lossless PNG export + vertical stitching."
        ),
    )

    @mcp.tool(
        name="Peek",
        description=(
            "Fast Windows screen inspector with TWO modes: "
            "(1) ZERO-OFFLOAD TEXT MODE (ocr=True, return_image=False): runs fast downscaled+cached RapidOCR and returns "
            "all text labels + exact physical screen centers [x,y] INLINE as pure text (zero MCP image offload!), "
            "plus saves compact JPEG to save_path for optional visual review. "
            "(2) VISUAL MODE (return_image=True): compact JPEG (~50KB) with optional crop=[x1,y1,x2,y2] and grid=True."
        ),
        annotations=ToolAnnotations(
            title="Peek",
            readOnlyHint=True,
            destructiveHint=False,
            idempotentHint=True,
            openWorldHint=False,
        ),
    )
    def _peek(
        crop: list[int] | None = None,
        max_width: int = 1280,
        quality: int = 78,
        grid: bool = False,
        ocr: bool = False,
        return_image: bool = True,
        save_path: str | None = None,
    ) -> list[Any]:
        return _get_core().run_peek(
            crop=crop,
            max_width=max_width,
            quality=quality,
            grid=grid,
            ocr=ocr,
            return_image=return_image,
            save_path=save_path,
        )

    @mcp.tool(
        name="BatchAct",
        description=(
            "Execute 1..8 atomic visible Windows GUI actions in ONE round-trip with per-step foreground guard, "
            "reliable Win32 TOPMOST-bounce switch_app, true Win32 modifier-hold shortcuts, IME-proof Unicode paste, "
            "pixel-diff circuit breaker, and LIVE local RapidOCR + OpenCV icon grounding! Defaults to return_image=False. "
            "Supported ops: 'switch_app', 'click' (optional inline 'wait'), 'click_text', 'find_icon_near', 'type', "
            "'shortcut' (str or list), 'move', 'drag', 'drag_rel', 'scroll', 'wait' (<=5s), 'clipboard_get', 'clipboard_set', 'ocr_scan'."
        ),
        annotations=ToolAnnotations(
            title="BatchAct",
            readOnlyHint=False,
            destructiveHint=True,
            idempotentHint=False,
            openWorldHint=False,
        ),
    )
    def _batch_act(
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
        return _get_core().run_batch_act(
            steps=steps,
            expected_window=expected_window,
            after_wait=after_wait,
            crop=crop,
            return_image=return_image,
            max_width=max_width,
            quality=quality,
            grid=grid,
            ocr=ocr,
            diff_check=diff_check,
            save_path=save_path,
        )

    @mcp.tool(
        name="WeChatSend",
        description=(
            "Fast (~1s) atomic WeChat message & native 12-series rotating 小熊虫 sticker sender. "
            "REQUIRES expected_chat (verified pre- and post-click via ~160ms dynamic split-pane top-left header OCR; "
            "supports BOTH compact avatar-rail and expanded sidebars, rejects 搜一搜, and anchors input left of right-split panes). "
            "Set clear_draft=True to clear stray text in the input box before pasting. "
            "sticker_mood: 'receive', 'deliver', 'working', 'ok', 'thanks', 'cheer', 'happy', 'festive', 'check', 'apology', 'auto'."
        ),
        annotations=ToolAnnotations(
            title="WeChatSend",
            readOnlyHint=False,
            destructiveHint=True,
            idempotentHint=False,
            openWorldHint=False,
        ),
    )
    def _wechat_send(
        expected_chat: str,
        text: str | None = None,
        sticker_mood: str | None = None,
        sticker_name: str | None = None,
        clear_draft: bool = False,
    ) -> dict[str, Any]:
        from windows_vision_mcp import wechat_fast
        if _HOT_RELOAD:
            wechat_fast = importlib.reload(wechat_fast)

        return wechat_fast.wechat_send_fast(
            text=text,
            sticker_mood=sticker_mood,
            sticker_name=sticker_name,
            expected_chat=expected_chat,
            clear_draft=clear_draft,
        )

    @mcp.tool(
        name="CanvaExportLongscroll",
        description=(
            "One-shot Canva Desktop lossless PNG ZIP export & vertical longscroll stitcher. "
            "Verifies the purple Download button is visible, saves a unique timestamped ZIP (via #32770 Alt+N), "
            "extracts pages in strict numeric order (1..N), and stitches a lossless vertical PNG."
        ),
        annotations=ToolAnnotations(
            title="CanvaExportLongscroll",
            readOnlyHint=False,
            destructiveHint=False,
            idempotentHint=False,
            openWorldHint=False,
        ),
    )
    def _canva_export(
        output_dir: str,
        prefix: str = "canva_longscroll",
        dl_button_loc: list[int] | None = None,
        timeout_sec: float = 35.0,
    ) -> dict[str, Any]:
        from windows_vision_mcp import canva_export
        if _HOT_RELOAD:
            canva_export = importlib.reload(canva_export)

        return canva_export.export_canva_longscroll(
            output_dir=output_dir,
            prefix=prefix,
            dl_button_loc=dl_button_loc,
            timeout_sec=timeout_sec,
        )

    return mcp


def main() -> None:
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    os.environ.setdefault("NO_COLOR", "1")
    if os.getenv("WINDOWS_VISION_PREWARM", "1").strip().lower() not in {"0", "false", "off"}:
        _vision.prewarm_ocr_async()
    mcp = build_server()
    mcp.run(transport="stdio", show_banner=False)


if __name__ == "__main__":
    main()
