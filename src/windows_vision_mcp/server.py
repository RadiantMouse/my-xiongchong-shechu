"""FastMCP stdio server entrypoint for windows-vision-mcp (with automatic hot-reload)."""

from __future__ import annotations

import asyncio
import importlib
import os
import sys
from typing import Any

from fastmcp import FastMCP
from mcp.types import ToolAnnotations

from windows_vision_mcp import core as _core, vision as _vision


_HOT_RELOAD = os.getenv("WINDOWS_VISION_HOT_RELOAD", "1").strip().lower() not in {"0", "false", "off"}
_CORE_PATH = os.path.abspath(_core.__file__)
_VISION_PATH = os.path.abspath(_vision.__file__)
_CORE_MTIME = os.path.getmtime(_CORE_PATH) if os.path.exists(_CORE_PATH) else 0.0
_VISION_MTIME = os.path.getmtime(_VISION_PATH) if os.path.exists(_VISION_PATH) else 0.0


def _get_core():
    global _core, _vision, _CORE_MTIME, _VISION_MTIME
    if not _HOT_RELOAD:
        return _core
    try:
        v_mt = os.path.getmtime(_VISION_PATH)
        c_mt = os.path.getmtime(_CORE_PATH)
        if v_mt != _VISION_MTIME:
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
            "Use Peek(ocr=True, return_image=False) for instant pure-text screen coordinates, "
            "and BatchAct(steps=[...], expected_window=..., return_image=False) for 1..8 atomic "
            "OCR/icon-grounded actions with foreground protection and pixel-diff verification."
        ),
    )

    @mcp.tool(
        name="Peek",
        description=(
            "Fast Windows screen inspector with TWO modes: "
            "(1) ZERO-OFFLOAD TEXT MODE (ocr=True, return_image=False): runs local RapidOCR (~0.5-0.9s) and returns "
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
            "true Win32 modifier-hold shortcuts (Shift+Right works!), IME-proof Unicode paste, pixel-diff circuit breaker, "
            "and LIVE local RapidOCR + OpenCV icon grounding! Defaults to return_image=False (zero offload; pass save_path "
            "when you want a clean JPEG snapshot to read at the end). "
            "Supported ops: "
            "'switch_app' ({name:'Canva'}), "
            "'click' ({loc:[x,y], button?:'left', clicks?:1}), "
            "'click_text' ({text:'Export', crop?:[...], offset?:[dx,dy], clicks?:1, index?:0}), "
            "'find_icon_near' ({text:'Label', side:'right'|'left', dist?:95, click?:true, drag?:[dx,dy], nudge?:['shift+right',2]}), "
            "'type' ({loc?:[x,y], text:'...', clear?:bool, press_enter?:bool, paste?:true}), "
            "'shortcut' ({keys:'shift+right', repeat?:2}), "
            "'move' ({loc:[x,y]}), "
            "'drag' ({from:[x1,y1], to:[x2,y2], duration?:0.2}), "
            "'drag_rel' ({loc?:[x,y], text?:'...', dx:12, dy:0, duration?:0.2}), "
            "'scroll' ({loc?:[x,y], direction:'up'|'down', wheel_times?:3}), "
            "'wait' ({sec:0.2}), 'clipboard_get' ({}), 'clipboard_set' ({text:'...'}), 'ocr_scan' ({crop?:[...]})."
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
