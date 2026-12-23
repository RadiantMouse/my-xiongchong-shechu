"""Local zero-offload vision primitives: RapidOCR, OpenCV icon centroid locator, pixel-diff, and grid JPEG."""

from __future__ import annotations

import io
import threading
from typing import Any

import cv2
import numpy as np
from PIL import Image as PILImage, ImageDraw, ImageFont


_OCR_ENGINE: Any = None
_OCR_LOCK = threading.Lock()


def get_ocr_engine() -> Any:
    """Lazily initialize and cache the local RapidOCR ONNX engine (thread-safe)."""
    global _OCR_ENGINE
    if _OCR_ENGINE is None:
        with _OCR_LOCK:
            if _OCR_ENGINE is None:
                from rapidocr_onnxruntime import RapidOCR

                _OCR_ENGINE = RapidOCR(det_use_cuda=False, cls_use_cuda=False, rec_use_cuda=False)
    return _OCR_ENGINE


def prewarm_ocr_async() -> None:
    """Warm up RapidOCR on a daemon thread at server startup so first call has minimal lag."""
    threading.Thread(target=get_ocr_engine, daemon=True).start()


def crop_pil(raw: PILImage.Image, crop: list[int] | None) -> tuple[PILImage.Image, list[int]]:
    orig_w, orig_h = raw.size
    if crop and len(crop) == 4:
        x1 = max(0, min(orig_w - 1, int(crop[0])))
        y1 = max(0, min(orig_h - 1, int(crop[1])))
        x2 = max(x1 + 1, min(orig_w, int(crop[2])))
        y2 = max(y1 + 1, min(orig_h, int(crop[3])))
        return raw.crop((x1, y1, x2, y2)), [x1, y1, x2, y2]
    return raw, [0, 0, orig_w, orig_h]


def run_ocr(img: PILImage.Image, origin_x: int = 0, origin_y: int = 0) -> list[dict[str, Any]]:
    """Run local RapidOCR (skipping angle classification for speed) and return REAL screen coords."""
    rgb = np.array(img.convert("RGB"))
    bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    ocr = get_ocr_engine()
    res, _ = ocr(bgr, use_det=True, use_cls=False, use_rec=True)
    items: list[dict[str, Any]] = []
    for box, text, score in (res or []):
        xs = [p[0] for p in box]
        ys = [p[1] for p in box]
        x1 = int(round(min(xs))) + origin_x
        y1 = int(round(min(ys))) + origin_y
        x2 = int(round(max(xs))) + origin_x
        y2 = int(round(max(ys))) + origin_y
        items.append(
            {
                "text": str(text),
                "score": round(float(score), 2),
                "bbox": [x1, y1, x2, y2],
                "center": [(x1 + x2) // 2, (y1 + y2) // 2],
            }
        )
    items.sort(key=lambda d: (d["bbox"][1] // 14, d["bbox"][0]))
    return items


def format_ocr_lines(items: list[dict[str, Any]], max_items: int = 40) -> str:
    if not items:
        return "OCR: (no text detected)"
    lines = [f"OCR ({len(items)} items, real screen coords):"]
    for it in items[:max_items]:
        lines.append(f"  {it['text']!r} center={it['center']} bbox={it['bbox']}")
    if len(items) > max_items:
        lines.append(f"  ... (+{len(items) - max_items} more)")
    return "\n".join(lines)


def find_text_match(items: list[dict[str, Any]], query: str, index: int = 0) -> dict[str, Any] | None:
    q = query.strip().lower()
    exact = [it for it in items if it["text"].strip().lower() == q]
    matches = exact or [it for it in items if q in it["text"].strip().lower()]
    if not matches:
        return None
    if index < 0 or index >= len(matches):
        return matches[0]
    return matches[index]


def find_icon_blob_near(
    raw: PILImage.Image,
    anchor_bbox: list[int],
    side: str = "right",
    dist: int = 95,
    pad_y: int = 12,
    min_area: int = 60,
) -> dict[str, Any] | None:
    """Locate the nearest prominent non-background graphic icon to the left/right of `anchor_bbox`."""
    ow, oh = raw.size
    ax1, ay1, ax2, ay2 = anchor_bbox
    sy1 = max(0, ay1 - pad_y)
    sy2 = min(oh, ay2 + pad_y)
    if side == "right":
        sx1 = min(ow - 1, ax2 + 2)
        sx2 = min(ow, ax2 + dist)
    elif side == "left":
        sx1 = max(0, ax1 - dist)
        sx2 = max(1, ax1 - 2)
    else:
        raise ValueError("side must be 'left' or 'right'")

    if sx2 - sx1 < 8 or sy2 - sy1 < 8:
        return None

    patch = np.array(raw.crop((sx1, sy1, sx2, sy2)).convert("RGB"), dtype=np.float32)
    border = np.concatenate(
        [patch[0, :, :], patch[-1, :, :], patch[:, 0, :], patch[:, -1, :]], axis=0
    )
    bg = np.median(border, axis=0)
    delta = np.linalg.norm(patch - bg, axis=2)
    mask = (delta > 32.0).astype(np.uint8) * 255

    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)

    num_labels, _, stats, centroids = cv2.connectedComponentsWithStats(mask, connectivity=8)
    best: dict[str, Any] | None = None
    best_score = -1.0
    anchor_cy = (ay1 + ay2) / 2.0

    for lbl in range(1, num_labels):
        x, y, w, h, area = stats[lbl]
        if area < min_area or w < 8 or h < 8:
            continue
        cx = sx1 + float(centroids[lbl][0])
        cy = sy1 + float(centroids[lbl][1])
        h_dist = abs((sx1 + x) - ax2) if side == "right" else abs(ax1 - (sx1 + x + w))
        v_dist = abs(cy - anchor_cy)
        score = float(area) / (1.0 + 0.08 * h_dist + 0.15 * v_dist)
        if score > best_score:
            best_score = score
            best = {
                "bbox": [int(sx1 + x), int(sy1 + y), int(sx1 + x + w), int(sy1 + y + h)],
                "center": [int(round(cx)), int(round(cy))],
                "area": int(area),
            }
    return best


def compute_pixel_diff(
    before_pil: PILImage.Image,
    after_pil: PILImage.Image,
    origin_x: int = 0,
    origin_y: int = 0,
) -> dict[str, Any]:
    """Compute changed pixel percentage and changed bounding box in real screen coordinates (~8ms)."""
    a = np.array(before_pil.convert("RGB"), dtype=np.int16)
    b = np.array(after_pil.convert("RGB"), dtype=np.int16)
    if a.shape != b.shape:
        return {"changed_pct": -1.0, "changed_bbox": None}
    diff_mask = np.max(np.abs(a - b), axis=2) > 12
    changed = int(np.count_nonzero(diff_mask))
    pct = round(100.0 * changed / max(1, diff_mask.size), 3)
    if changed == 0:
        return {"changed_pct": 0.0, "changed_bbox": None}
    ys, xs = np.nonzero(diff_mask)
    return {
        "changed_pct": pct,
        "changed_bbox": [
            int(xs.min()) + origin_x,
            int(ys.min()) + origin_y,
            int(xs.max()) + origin_x,
            int(ys.max()) + origin_y,
        ],
    }


def draw_coord_grid(img: PILImage.Image, origin_x: int, origin_y: int, scale: float) -> PILImage.Image:
    """Draw translucent cyan ruler lines labeled with real physical screen coordinates."""
    out = img.convert("RGBA")
    overlay = PILImage.new("RGBA", out.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    w, h = out.size

    screen_w = w / scale
    step = 100 if screen_w <= 1100 else 200
    try:
        font = ImageFont.truetype("arial.ttf", 13)
    except Exception:
        font = ImageFont.load_default()

    sx = ((origin_x + step - 1) // step) * step
    while True:
        ix = int(round((sx - origin_x) * scale))
        if ix >= w:
            break
        if ix >= 0:
            draw.line([(ix, 0), (ix, h)], fill=(0, 210, 255, 95), width=1)
            draw.rectangle([ix + 2, 2, ix + 38, 18], fill=(0, 0, 0, 165))
            draw.text((ix + 4, 3), str(sx), fill=(0, 240, 255, 255), font=font)
        sx += step

    sy = ((origin_y + step - 1) // step) * step
    while True:
        iy = int(round((sy - origin_y) * scale))
        if iy >= h:
            break
        if iy >= 0:
            draw.line([(0, iy), (w, iy)], fill=(0, 210, 255, 95), width=1)
            draw.rectangle([2, iy + 2, 42, iy + 18], fill=(0, 0, 0, 165))
            draw.text((4, iy + 3), str(sy), fill=(0, 240, 255, 255), font=font)
        sy += step

    return PILImage.alpha_composite(out, overlay).convert("RGB")


def encode_jpeg(
    cropped: PILImage.Image,
    crop_rect: list[int],
    orig_size: tuple[int, int],
    *,
    max_width: int = 1280,
    quality: int = 78,
    grid: bool = False,
) -> tuple[bytes, dict[str, Any]]:
    cw, ch = cropped.size
    max_width = max(320, min(2560, int(max_width)))
    quality = max(40, min(95, int(quality)))
    if cw > max_width:
        scale = max_width / float(cw)
        img = cropped.resize((max_width, max(1, int(round(ch * scale)))), PILImage.Resampling.LANCZOS)
    else:
        scale = 1.0
        img = cropped

    if grid:
        img = draw_coord_grid(img, crop_rect[0], crop_rect[1], scale)
    elif img.mode != "RGB":
        img = img.convert("RGB")

    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=quality, optimize=True)
    jpeg_bytes = buf.getvalue()
    buf.close()

    meta = {
        "screen_size": [orig_size[0], orig_size[1]],
        "crop": crop_rect,
        "image_size": list(img.size),
        "coord_scale_to_screen": round(1.0 / scale, 6),
        "bytes": len(jpeg_bytes),
    }
    return jpeg_bytes, meta
