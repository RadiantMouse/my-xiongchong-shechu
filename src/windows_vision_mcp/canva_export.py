"""One-shot Canva Desktop lossless PNG ZIP export & vertical longscroll stitcher.

Follows all Canva safety rules:
- Never sends Alt before clicking Download (prevents closing the export popover)
- Saves to a unique timestamped ZIP filename via Windows #32770 Alt+N (never overwrites prior approved exports)
- Extracts PNG pages in strict numeric order (1.png, 2.png, ...) and stitches a lossless vertical PNG
"""

from __future__ import annotations

import ctypes
import time
import zipfile
from pathlib import Path
from typing import Any

from PIL import Image

from windows_vision_mcp import win32_io


user32 = ctypes.windll.user32


def _find_save_dialog() -> int:
    found: list[int] = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def _cb(hwnd: int, _lparam: int) -> bool:
        if not user32.IsWindowVisible(hwnd):
            return True
        cls = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(hwnd, cls, 64)
        if cls.value == "#32770":
            tlen = user32.GetWindowTextLengthW(hwnd)
            buf = ctypes.create_unicode_buffer(tlen + 1)
            user32.GetWindowTextW(hwnd, buf, tlen + 1)
            if any(k in buf.value.lower() for k in ("另存为", "save", "canva", "导出", "下载")):
                found.append(int(hwnd))
        return True

    user32.EnumWindows(_cb, 0)
    return found[0] if found else 0


def stitch_png_zip(zip_path: Path, output_png: Path, extract_dir: Path | None = None) -> dict[str, Any]:
    """Extract numbered PNG pages from a Canva export ZIP and stitch them vertically losslessly."""
    if not zip_path.exists():
        return {"ok": False, "error": f"ZIP not found: {zip_path}"}

    target_extract = extract_dir or zip_path.with_suffix("")
    target_extract.mkdir(parents=True, exist_ok=True)
    output_png.parent.mkdir(parents=True, exist_ok=True)

    pages: list[tuple[str, Image.Image]] = []
    with zipfile.ZipFile(zip_path, "r") as zf:
        names = [n for n in zf.namelist() if n.lower().endswith(".png")]
        if not names:
            return {"ok": False, "error": f"No PNG pages found inside {zip_path.name}"}

        def _sort_key(n: str) -> tuple[int, str]:
            stem = Path(n).stem
            return (int(stem) if stem.isdigit() else 999, n)

        names.sort(key=_sort_key)
        for n in names:
            p = target_extract / Path(n).name
            p.write_bytes(zf.read(n))
            pages.append((Path(n).name, Image.open(p).convert("RGB")))

    width = max(im.width for _, im in pages)
    normalized: list[Image.Image] = []
    for _name, im in pages:
        if im.width != width:
            nh = int(round(im.height * width / im.width))
            im = im.resize((width, nh), Image.Resampling.LANCZOS)
        normalized.append(im)

    total_h = sum(im.height for im in normalized)
    stitched = Image.new("RGB", (width, total_h))
    y = 0
    for im in normalized:
        stitched.paste(im, (0, y))
        y += im.height

    stitched.save(output_png, format="PNG", optimize=True)
    return {
        "ok": True,
        "zip_path": str(zip_path),
        "extract_dir": str(target_extract),
        "output_png": str(output_png),
        "pages": len(pages),
        "size": list(stitched.size),
        "size_mb": round(output_png.stat().st_size / (1024 * 1024), 2),
    }


def export_canva_longscroll(
    *,
    output_dir: str,
    prefix: str = "canva_longscroll",
    dl_button_loc: list[int] | None = None,
    timeout_sec: float = 35.0,
) -> dict[str, Any]:
    """Click Canva's visible purple Download button, save a timestamped ZIP, and stitch a lossless PNG."""
    t0 = time.perf_counter()
    downloads = Path.home() / "Downloads"
    stamp = time.strftime("%m%d_%H%M%S")
    zip_name = f"{prefix}_{stamp}.zip"
    target_zip = downloads / zip_name

    # Default purple Download button coordinate on maximized 2560x1600 Canva Desktop
    bx, by = (int(dl_button_loc[0]), int(dl_button_loc[1])) if dl_button_loc and len(dl_button_loc) == 2 else (2240, 1020)

    # Verify purple Download button is visible before clicking (~2ms 1x1 grab prevents blind misclicks)
    r, g, b = win32_io.get_screenshot(crop=[bx, by, bx + 1, by + 1]).getpixel((0, 0))
    if not (b > 180 and r > 90 and g < 120):
        return {
            "ok": False,
            "error": (
                f"Canva purple Download button not visible at ({bx},{by}) (rgb=({r},{g},{b})). "
                "Open Export -> Download -> PNG -> All pages first."
            ),
        }

    before_zips = {p.name for p in downloads.glob("*.zip")}
    win32_io.click_mouse((bx, by), button="left", clicks=1)
    time.sleep(0.8)
    r2, g2, b2 = win32_io.get_screenshot(crop=[bx, by, bx + 1, by + 1]).getpixel((0, 0))
    if b2 > 180 and r2 > 90 and g2 < 120:
        # First click only activated Canva window; click once more to trigger download
        win32_io.click_mouse((bx, by), button="left", clicks=1)

    saved_zip: Path | None = None
    deadline = time.perf_counter() + max(10.0, float(timeout_sec))
    while time.perf_counter() < deadline:
        dlg = _find_save_dialog()
        if dlg:
            user32.SetForegroundWindow(dlg)
            time.sleep(0.2)
            win32_io.send_shortcut("alt+n")
            time.sleep(0.15)
            win32_io.paste_unicode(zip_name, restore_prior=False)
            time.sleep(0.15)
            win32_io.send_shortcut("enter")
            time.sleep(0.4)
            break
        new_zips = [p for p in downloads.glob("*.zip") if p.name not in before_zips]
        if new_zips:
            saved_zip = max(new_zips, key=lambda p: p.stat().st_mtime)
            break
        time.sleep(0.4)

    while time.perf_counter() < deadline:
        if saved_zip is None and target_zip.exists():
            saved_zip = target_zip
        if saved_zip is None:
            new_zips = [p for p in downloads.glob("*.zip") if p.name not in before_zips]
            if new_zips:
                saved_zip = max(new_zips, key=lambda p: p.stat().st_mtime)
        if saved_zip and saved_zip.exists() and saved_zip.stat().st_size > 50_000:
            s1 = saved_zip.stat().st_size
            time.sleep(0.45)
            if saved_zip.stat().st_size == s1:
                break
        time.sleep(0.4)

    if not saved_zip or not saved_zip.exists():
        return {"ok": False, "error": f"Timed out waiting for Canva ZIP download ({timeout_sec}s)."}

    out_dir = Path(output_dir)
    out_png = out_dir / f"{prefix}_{stamp}.png"
    extract_dir = out_dir / f"{prefix}_pages_{stamp}"
    res = stitch_png_zip(saved_zip, out_png, extract_dir=extract_dir)
    res["elapsed_s"] = round(time.perf_counter() - t0, 1)
    return res
