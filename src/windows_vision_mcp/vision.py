"""Local zero-offload vision primitives: fast downscaled RapidOCR + frame cache, OpenCV icon centroid,
pixel-diff, Set-of-Mark live JPEG encoder, and grid JPEG.
"""

from __future__ import annotations

import io
import threading
import time
from typing import Any

import cv2
import numpy as np
from PIL import Image as PILImage, ImageDraw, ImageFont


_OCR_ENGINE: Any = None
_OCR_LOCK = threading.Lock()
_OCR_CACHE_LOCK = threading.Lock()
_OCR_CACHE: dict[str, Any] = {
    "rect": None,
    "thumb": None,
    "items": None,
    "ts": 0.0,
}


def get_ocr_engine() -> Any:
    """Lazily initialize and cache the local RapidOCR ONNX engine (thread-safe)."""
    global _OCR_ENGINE
    if _OCR_ENGINE is None:
        with _OCR_LOCK:
            if _OCR_ENGINE is None:
                from rapidocr_onnxruntime import RapidOCR

                # Pin intra_op_num_threads=4 (avoids hybrid-CPU thread thrashing) and det_limit_type='max'
                # (prevents small crops like 325x60 headers from being upscaled 12x to 4000x736!).
                _OCR_ENGINE = RapidOCR(
                    det_limit_type="max",
                    det_limit_side_len=960,
                    intra_op_num_threads=4,
                    inter_op_num_threads=1,
                    det_use_cuda=False,
                    cls_use_cuda=False,
                    rec_use_cuda=False,
                )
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


def _make_thumb(bgr: np.ndarray) -> np.ndarray:
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    return cv2.resize(gray, (48, 30), interpolation=cv2.INTER_AREA)


def compute_frame_thumb(raw: PILImage.Image) -> np.ndarray:
    """Compute a tiny 64x40 grayscale fingerprint (<1ms) to detect screen changes."""
    small = raw.resize((64, 40), PILImage.Resampling.BILINEAR).convert("L")
    return np.asarray(small, dtype=np.int16)


def has_screen_changed(
    prev_thumb: np.ndarray | None,
    curr_thumb: np.ndarray,
    *,
    pixel_delta: int = 8,
    min_changed_pct: float = 0.35,
) -> bool:
    if prev_thumb is None or prev_thumb.shape != curr_thumb.shape:
        return True
    diff = np.abs(curr_thumb - prev_thumb) > pixel_delta
    pct = 100.0 * float(np.count_nonzero(diff)) / max(1, diff.size)
    return pct >= min_changed_pct


def run_ocr(
    img: PILImage.Image,
    origin_x: int = 0,
    origin_y: int = 0,
    *,
    max_side: int = 1280,
    use_cache: bool = True,
) -> list[dict[str, Any]]:
    """Run fast local RapidOCR with smart downscaling + frame-diff cache, returning REAL screen coords."""
    rgb = np.asarray(img.convert("RGB"))
    bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    h, w = bgr.shape[:2]
    rect_key = (origin_x, origin_y, w, h, max_side)

    thumb = _make_thumb(bgr) if use_cache else None
    if use_cache and thumb is not None:
        with _OCR_CACHE_LOCK:
            if (
                _OCR_CACHE["rect"] == rect_key
                and _OCR_CACHE["thumb"] is not None
                and (time.perf_counter() - _OCR_CACHE["ts"]) < 6.0
            ):
                delta = np.max(np.abs(thumb.astype(np.int16) - _OCR_CACHE["thumb"].astype(np.int16)))
                if int(delta) < 6 and _OCR_CACHE["items"] is not None:
                    return list(_OCR_CACHE["items"])

    scale = 1.0
    if max_side > 0 and max(w, h) > max_side:
        scale = max_side / float(max(w, h))
        nw = max(32, int(round(w * scale)))
        nh = max(32, int(round(h * scale)))
        ocr_in = cv2.resize(bgr, (nw, nh), interpolation=cv2.INTER_AREA)
    else:
        ocr_in = bgr

    ocr = get_ocr_engine()
    res, _ = ocr(ocr_in, use_det=True, use_cls=False, use_rec=True)
    inv_scale = 1.0 / scale
    items: list[dict[str, Any]] = []
    for box, text, score in (res or []):
        xs = [p[0] * inv_scale for p in box]
        ys = [p[1] * inv_scale for p in box]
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

    if use_cache and thumb is not None:
        with _OCR_CACHE_LOCK:
            _OCR_CACHE["rect"] = rect_key
            _OCR_CACHE["thumb"] = thumb
            _OCR_CACHE["items"] = list(items)
            _OCR_CACHE["ts"] = time.perf_counter()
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
    a = np.asarray(before_pil.convert("RGB"), dtype=np.int16)
    b = np.asarray(after_pil.convert("RGB"), dtype=np.int16)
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


def snap_target_near_patch(
    raw: PILImage.Image,
    query: str,
    approx_px: int,
    approx_py: int,
    *,
    half_w: int = 240,
    half_h: int = 130,
) -> dict[str, Any] | None:
    """Ultra-fast (~35-90ms) Local Patch Magnetic Snap: runs RapidOCR only inside a tiny crop around
    the model's approximate (x, y) coordinate to lock onto the exact pixel center of `query`."""
    ow, oh = raw.size
    x1 = max(0, int(approx_px) - half_w)
    y1 = max(0, int(approx_py) - half_h)
    x2 = min(ow, int(approx_px) + half_w)
    y2 = min(oh, int(approx_py) + half_h)
    if x2 - x1 < 24 or y2 - y1 < 20:
        return None
    patch = raw.crop((x1, y1, x2, y2))
    items = run_ocr(patch, origin_x=x1, origin_y=y1, max_side=640, use_cache=False)
    hit = find_text_match(items, query, index=0)
    return hit


def encode_live_frame(
    raw: PILImage.Image,
    *,
    max_width: int = 960,
    quality: int = 66,
    controls: list[dict[str, Any]] | None = None,
    ruler_ticks: bool = True,
) -> bytes:
    """Fast OpenCV JPEG encoder (~15-45ms) with subtle 0..1000 border ticks and optional UIA tags."""
    ow, oh = raw.size
    scale = min(1.0, max_width / float(ow))
    nw, nh = max(64, int(round(ow * scale))), max(64, int(round(oh * scale)))

    rgb = np.asarray(raw.convert("RGB"))
    bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    if scale < 1.0:
        bgr = cv2.resize(bgr, (nw, nh), interpolation=cv2.INTER_AREA)

    if ruler_ticks:
        # Subtle 0..1000 edge ticks so Gemini Live estimates normalized (x,y) coordinates accurately
        for val in range(100, 1000, 100):
            tx = int(round(val / 1000.0 * nw))
            ty = int(round(val / 1000.0 * nh))
            cv2.line(bgr, (tx, 0), (tx, 7), (45, 210, 255), 1)
            cv2.putText(bgr, str(val), (max(2, tx - 10), 16), cv2.FONT_HERSHEY_SIMPLEX, 0.28, (30, 30, 30), 2, cv2.LINE_AA)
            cv2.putText(bgr, str(val), (max(2, tx - 10), 16), cv2.FONT_HERSHEY_SIMPLEX, 0.28, (90, 230, 255), 1, cv2.LINE_AA)
            cv2.line(bgr, (0, ty), (7, ty), (45, 210, 255), 1)
            cv2.putText(bgr, str(val), (8, min(nh - 2, ty + 3)), cv2.FONT_HERSHEY_SIMPLEX, 0.28, (30, 30, 30), 2, cv2.LINE_AA)
            cv2.putText(bgr, str(val), (8, min(nh - 2, ty + 3)), cv2.FONT_HERSHEY_SIMPLEX, 0.28, (90, 230, 255), 1, cv2.LINE_AA)

    if controls:
        for c in controls[:50]:
            x1, y1, x2, y2 = [int(round(v * scale)) for v in c["bbox"]]
            cid = str(c["id"])
            cv2.rectangle(bgr, (x1, y1), (x2, y2), (36, 191, 251), 1)
            tag_w = 10 + 7 * len(cid)
            tx1 = max(0, min(nw - tag_w - 2, x1))
            ty1 = max(0, y1 - 13)
            cv2.rectangle(bgr, (tx1, ty1), (tx1 + tag_w, ty1 + 13), (24, 34, 48), -1)
            cv2.putText(
                bgr,
                cid,
                (tx1 + 2, ty1 + 10),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.35,
                (110, 231, 255),
                1,
                cv2.LINE_AA,
            )

    ok, buf = cv2.imencode(".jpg", bgr, [int(cv2.IMWRITE_JPEG_QUALITY), int(quality)])
    if not ok:
        raise RuntimeError("cv2.imencode failed for live frame")
    return buf.tobytes()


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
