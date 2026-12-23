---
name: windows-vision-control
description: High-speed zero-offload Windows desktop GUI automation using windows-vision-mcp (RapidOCR Peek, OpenCV icon centroid find_icon_near, <=8-step BatchAct, true Win32 shortcuts, and flash subagent delegation). Use when visually inspecting or editing native Windows apps (Canva Desktop, WeChat, Jianying, Office); do not use for normal web browsing (use browser) or local web app testing (use Playwright).
---

# Windows Vision GUI Control Workflow

Use **`windows-vision-mcp`** (`Peek` + `BatchAct`) to eliminate image-offload round-trip latency while keeping every desktop click visually grounded and safe.

## Core Speed Pattern (3-Turn Loop)

1. **Locate (Zero Offload)**: Call `Peek(crop=[...], ocr=True, return_image=False, save_path=...)` or `BatchAct(steps=[{"op":"switch_app","name":"..."}], ocr=True, return_image=False)` to obtain exact physical screen coordinates inline as pure text (~0.5–0.9s local).
2. **Act (1–8 Atomic Steps)**: Call `BatchAct(steps=[...], expected_window="...", return_image=False, diff_check=True, save_path=...)`:
   - Prefer `click_text` for toolbar buttons, tabs, and menu items (aborts cleanly if UI state changed).
   - Use `find_icon_near` (`side: "left"|"right"`, with `click`, `drag: [dx, dy]`, or `nudge: ["shift+right", 2]`) to target icons next to text labels without manual coordinate guessing.
   - Keep `paste: true` (default) on `type` to stay 100% immune to CJK IME interference; set `paste: false` only when an app requires live keystroke hooks (such as typing `@` to open a group mention menu).
3. **Verify Aesthetics (1 Final Look)**: Inspect `save_path` once via `read_file` when visual alignment, typography, or layout aesthetics matter—or delegate repetitive multi-element visual edits to a lightweight `flash` subagent with `EnableMCPTools=true`.

## Practical App Patterns

- **Design Canvas Apps (e.g. Canva Desktop)**:
  - If clicking an icon hits a larger text box stacked above it in Z-order, open `调整图层` / Layers via `click_text`, select the icon layer directly, then nudge with `shortcut("shift+right", repeat=N)`.
  - For mixed-style text boxes (different colors/sizes inside one box), avoid `Ctrl+A` + paste; use `Ctrl+Home` / `Ctrl+End` + `Delete` / `Backspace` + targeted `type` to keep formatting intact.
  - **Cropped Preview First**: For micro-tweaks requested by reviewers, compose a clean cropped preview image of only the changed area(s) and send it for sign-off before running a full multi-page export.
  - For exporting multi-page PNG ZIPs cleanly without filename-collision overwrite prompts, use `shortcut("alt+n")` inside the Windows `#32770` Save As dialog and type a unique timestamped `.zip` filename before pressing Enter, then stitch extracted pages losslessly with Python `PIL`.
- **Desktop Messaging Apps (e.g. WeChat) & Active Follow-Up**:
  - Always verify the exact active chat/group header via OCR before pasting files or sending messages.
  - Copy local images/files with PowerShell `Set-Clipboard -Path "<file>"`, focus the input box, `ctrl+v`, verify preview, then click Send.
  - Trigger real `@` mentions with `type(text="@", paste=False)`, OCR-locate the target member in the popup, and click it.
  - **5-Minute Active Watch**: After sending a local preview for approval, schedule a lightweight timer (e.g. 45–60s intervals, up to 5 minutes total) to check for replies automatically—continuing tweaks or exporting the final deliverable as soon as approved.
  - **Private Persona Layer**: Keep any personal tone rules, sticker-pack preferences, and contact honorifics in a private local memory file (outside the shared plugin/repo) and layer them on top at runtime.
