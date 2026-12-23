# Windows Desktop GUI Automation Safety Rules

Follow these hard safety rules whenever controlling Windows desktop applications visually:

1. **No Blind Multi-Step Scripts**: Never run long blind `pyautogui` scripts across multiple pages/screens when you cannot inspect live state. Use `windows-vision-mcp` (`Peek` + `BatchAct`, max 8 visible steps per call).
2. **Zero-Offload First, Visual Check Last**: During locating and editing, use `Peek(ocr=True, return_image=False)` and `BatchAct(return_image=False, save_path=...)` so coordinates return inline as pure text with zero binary-image offload turns. Open the saved JPEG with `read_file` only for layout/aesthetic verification.
3. **Foreground & Target Verification**: Always pass `expected_window` (e.g. `"canva"`, `"weixin"`, `"code"`) to `BatchAct` so popup notifications cannot hijack clicks. Prefer `click_text` and `find_icon_near` over hardcoded coordinates so collapsed panels abort safely instead of mis-clicking.
4. **Pixel-Diff Circuit Breaker**: Keep `diff_check=True` enabled. If `changed_pct` or `changed_bbox` unexpectedly expands beyond the target region (wrong layer moved or background shifted), immediately undo (`ctrl+z`) and inspect before retrying.
5. **Versioned Outputs & Non-Destructive Recovery**: Never overwrite previously approved exports—always write timestamped/versioned filenames. If a page layout gets heavily corrupted, restore via the app's Version History first rather than guessing dozens of undos.
6. **Strict Time Budget & Stop-Loss**: Respect user time budgets (default <=5 min for single tweaks). If a localized issue fails twice or exceeds the time budget, stop immediately, restore the clean pre-task state, and report the exact root cause honestly.
