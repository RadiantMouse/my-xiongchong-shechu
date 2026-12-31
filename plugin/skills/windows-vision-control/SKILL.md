---
name: windows-vision-control
description: Drive Windows desktop apps & web studios via Windows Vision MCP v1.6: Peek OCR, BatchAct (inline wait), compact/split-safe WeChatSend (12-series stickers), and CanvaExportLongscroll. Not for plain browsing (browser) or Playwright tests.
---

# Windows Vision MCP Workflow (v1.6)

## Core Tools

1. **Locate (`Peek`, Zero Offload)**:
   - Call `Peek(crop=[...], ocr=True, return_image=False, save_path=...)` to get physical screen coordinates inline as pure text (accelerated by `mss` + downscaled/cached RapidOCR).
   - Open `save_path` via `read_file` only when visual layout verification is needed.
2. **Act (`BatchAct`, 1–8 Atomic Steps)**:
   - Call `BatchAct(steps=[...], expected_window="...", return_image=False, diff_check=True, save_path=...)`.
   - Use `switch_app` (largest visible window + Win32 `TOPMOST->NOTOPMOST` bounce), `click_text` (live OCR grounding), and `find_icon_near` (`side: "left"|"right"` with `click`/`drag`/`nudge`).
   - Pass inline `"wait": 0.6` on `click`/`click_text`/`shortcut` when driving reactive web editors (e.g. Xiumi/Canva galleries) so rapid clicks are not dropped without burning extra steps.
   - Keep `paste: true` (default) on `type` for IME-proof Unicode input; set `paste: false` only for live triggers like `@` mentions.
3. **Fast WeChat Reply (`WeChatSend`)**:
   - Call `WeChatSend(expected_chat="...", text="...", sticker_mood="receive|deliver|working|ok|thanks|cheer|happy|festive|check|apology|auto", clear_draft=False)`.
   - `expected_chat` is strictly required and verified pre- and post-click against the dynamically detected top-left chat header (supports BOTH compact avatar-rail ~178px and expanded sidebars, rejects `搜一搜`, and anchors input left of right-side split panes).
   - Automatically clamps emoji popup center in compact mode and rotates natively across 12 work-safe sticker series (~1s/sticker); `apology` stickers are explicit-only.
4. **Canva Lossless Export (`CanvaExportLongscroll`)**:
   - After opening Canva's `Export -> Download -> PNG -> All pages` popover, call `CanvaExportLongscroll(output_dir="...", prefix="...")`.
   - Verifies the purple Download button, saves a unique timestamped ZIP via `#32770` `Alt+N`, and stitches pages `1..N` losslessly into a vertical PNG.
