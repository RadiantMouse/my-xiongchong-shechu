# 我的小熊虫社畜 · Windows Vision MCP 🐻👑

> **我的小熊虫社畜（Windows Vision MCP）** — Zero-offload local visual GUI automation MCP server for Windows 10/11, built for AI coding & desktop agents (Antigravity, Claude Desktop, Cursor, Windsurf, Cline).

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB.svg)](pyproject.toml)
[![Platform: Windows](https://img.shields.io/badge/Platform-Windows%2010%2F11-0078D6.svg)](#)

## Why This Exists / 为什么做它？

Traditional GUI MCP servers return full-resolution PNG screenshots (~800 KB–2 MB) on every single click. Many MCP hosts automatically offload binary images to disk (`Resource offloaded`), forcing an extra LLM turn (`read_file`) just to see the screen—turning a 5-second UI tweak into 2–5 minutes of cloud round-trips.

**Windows Vision MCP** breaks that latency wall:

| Capability | Vanilla Screenshot MCP | **Windows Vision MCP** |
| :--- | :--- | :--- |
| **Find text / button coords** | PNG -> Offload -> `read_file` -> guess `[x,y]` (3 turns, ~35s) | Local **RapidOCR (ONNX)** inline pure-text JSON (**1 turn, ~0.5–0.9s, zero offload**) |
| **Click icons next to text** | Visual guessing | **`find_icon_near`**: OCR anchor + 3ms **OpenCV** non-background centroid |
| **Multi-step edits** | 1 click per LLM round-trip | **`BatchAct`**: 1–8 atomic visible ops in 1 call (hard-capped at 8 to prevent blind scripts) |
| **Shortcuts & CJK input** | `SendKeys` drops Chinese/IME symbols; `Shift+Right` often fails | Pure Win32 `keybd_event` modifier hold + `CF_UNICODETEXT` clipboard paste |
| **Safety** | Blind mis-clicks on popups / wrong windows | Per-step **foreground window/process guard** + 8ms **before/after pixel-diff bbox** |
| **Dependencies** | 80+ packages (`comtypes` / `uiautomation` COM issues) | **6 lightweight packages**, pure `ctypes` Win32 I/O, DPI-aware (`SetProcessDpiAwareness(2)`) |
| **Developer DX** | Restart MCP server on every edit | Built-in **hot-reload** of `core.py` & `vision.py` (0s iteration) |

---

## Quick Install / 一行安装（任意 Windows 电脑可用）

### 1. Run directly via `uvx` (Recommended — zero manual setup)

Make sure [`uv`](https://docs.astral.sh/uv/) is installed, then add to your MCP client config (`mcp_config.json`, `claude_desktop_config.json`, or Cursor MCP settings):

```json
{
  "mcpServers": {
    "windows-vision-mcp": {
      "command": "uvx",
      "args": [
        "--from",
        "git+https://github.com/RadiantMouse/my-xiongchong-shechu",
        "windows-vision-mcp"
      ]
    }
  }
}
```

### 2. Permanent local install (instant startup, zero cold check)

```powershell
uv tool install git+https://github.com/RadiantMouse/my-xiongchong-shechu
```

Then configure `"command": "windows-vision-mcp"` (or `%USERPROFILE%\.local\bin\windows-vision-mcp.exe`).

### 3. Antigravity Plugin Bundle

Copy the `plugin/` directory from this repository into `%USERPROFILE%\.gemini\config\plugins\windows-vision\` to install the complete bundle (MCP server + zero-offload visual skill + 10 battle-tested desktop GUI safety & client-delivery rules: **cropped preview before full export**, **5-minute active follow-up watch**, **mixed-style caret protection**, **pixel-diff circuit breaker**, and **strict privacy separation** so personal contacts/tone rules stay strictly local) as a single toggleable plugin.

---

## Tools Reference / 工具说明

### `Peek`
Fast screen inspector with two modes:
- **Zero-offload text mode** (`ocr=True, return_image=False`): Runs local RapidOCR and returns real physical screen coordinates inline as pure text, saving a compact JPEG to `save_path` for optional visual inspection.
- **Visual mode** (`return_image=True`): Returns a compact cropped JPEG (~40–80 KB) with optional `grid=True` physical-coordinate ruler lines.

### `BatchAct`
Executes **1 to 8** atomic visible GUI steps in one round-trip (rejects `>8` steps by design to eliminate blind multi-page scripts):
- `switch_app`: Bring a target window to foreground by title or process substring (e.g. `{"op": "switch_app", "name": "Canva"}`).
- `click_text`: Live OCR-locate visible text and click its center (`+ offset`); aborts cleanly if not found.
- `find_icon_near`: Anchor to OCR text, locate the adjacent graphic icon via OpenCV contour segmentation, and click / drag / nudge (`nudge: ["shift+right", 2]`).
- `click` / `move` / `drag` / `drag_rel` / `scroll` / `wait`
- `type`: IME-proof Unicode clipboard paste (`paste: true`, default) or direct `SendInput` Unicode typing (`paste: false`, useful for triggering app mention menus like `@`).
- `shortcut`: True Win32 modifier-hold key combinations (`shift+right`, `ctrl+a`, `ctrl+z`, `alt+n`, etc.) with `repeat`.
- `clipboard_get` / `clipboard_set` / `ocr_scan`
- **Built-in guards**: `expected_window` is verified before **every** step; `diff_check=True` reports exact changed pixel percentage and screen bounding box.

---

## Architecture / 项目结构

```text
windows-vision-mcp/
├── pyproject.toml                 # Hatchling package & `windows-vision-mcp` entrypoint
├── src/windows_vision_mcp/
│   ├── win32_io.py                # Pure ctypes DPI-aware Win32 mouse/keyboard/clipboard/window I/O
│   ├── vision.py                  # RapidOCR (use_cls=False), OpenCV icon centroid, pixel-diff, coord grid
│   ├── core.py                    # Peek & BatchAct engine with safety caps and guards
│   └── server.py                  # FastMCP stdio host + hot-reload + async OCR pre-warm
├── plugin/                        # Portable Antigravity Plugin bundle (plugin.json, skills, rules, logo)
└── tests/
    └── test_vision_core.py        # End-to-end OCR, icon centroid, pixel-diff, guard & MCP stdio tests
```

## Run Tests / 本地验证

```powershell
uv run --with pytest python tests/test_vision_core.py
```

## License

MIT © 2026 RadiantMouse
