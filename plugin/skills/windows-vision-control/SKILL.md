---
name: windows-vision-control
description: Drive native Windows apps via zero-offload Windows Vision MCP: Peek OCR, BatchAct, strict-verified WeChatSend (12-series rotating stickers), and CanvaExportLongscroll. Not for web browsing (use browser) or web testing (use Playwright).
---

# Windows Vision MCP Workflow (v1.5)

## Core Tools

1. **Locate (`Peek`, Zero Offload)**:
   - Call `Peek(crop=[...], ocr=True, return_image=False, save_path=...)` to get physical screen coordinates inline as pure text (accelerated by `mss` + downscaled/cached RapidOCR).
   - Open `save_path` via `read_file` only when visual layout verification is needed.
2. **Act (`BatchAct`, 1–8 Atomic Steps)**:
   - Call `BatchAct(steps=[...], expected_window="...", return_image=False, diff_check=True, save_path=...)`.
   - Use `switch_app` (largest visible window + Win32 `TOPMOST->NOTOPMOST` bounce), `click_text` (live OCR grounding), and `find_icon_near` (`side: "left"|"right"` with `click`/`drag`/`nudge`).
   - Keep `paste: true` (default) on `type` for IME-proof Unicode input; set `paste: false` only for live triggers like `@` mentions.
3. **Fast WeChat Reply (`WeChatSend`)**:
   - Call `WeChatSend(expected_chat="...", text="...", sticker_mood="receive|deliver|working|ok|thanks|cheer|happy|festive|check|apology|auto")`.
   - `expected_chat` is strictly required and verified against only the top-left chat header (rejecting side panes like `搜一搜`) before clicking or sending.
   - Rotates natively across 12 work-safe sticker series (~1s/sticker); `apology` stickers are explicit-only.
4. **Canva Lossless Export (`CanvaExportLongscroll`)**:
   - After opening Canva's `Export -> Download -> PNG -> All pages` popover, call `CanvaExportLongscroll(output_dir="...", prefix="...")`.
   - Verifies the purple Download button, saves a unique timestamped ZIP via `#32770` `Alt+N`, and stitches pages `1..N` losslessly into a vertical PNG.
