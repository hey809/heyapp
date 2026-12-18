"""OCR for ID documents: card crop (largest four-sided outline, perspective-corrected), upscale, RapidOCR.

RapidOCR = PaddleOCR's PP-OCR models (Apache-2.0) run with ONNX Runtime; the models ship inside the
`rapidocr-onnxruntime` wheel. The recognition model is the Chinese + English one: Latin text and digits read well,
Devanagari / Arabic / Cyrillic are NOT read (known limit, VERIFICATION.md)."""

from __future__ import annotations

import threading
from dataclasses import dataclass
from functools import lru_cache

import numpy as np


@dataclass
class Line:
    text: str
    score: float
    x0: float
    y0: float
    x1: float
    y1: float
    parts: tuple = ()  # a merged row: the texts of its boxes, left to right

    @property
    def cy(self) -> float:
        return (self.y0 + self.y1) / 2

    @property
    def h(self) -> float:
        return self.y1 - self.y0


_lock = threading.Lock()


@lru_cache(maxsize=1)
def _engine():
    from rapidocr_onnxruntime import RapidOCR  # noqa: PLC0415

    return RapidOCR()


def warm_up() -> None:
    _engine()


def sharpness(img: np.ndarray) -> float:
    """Laplacian variance at a fixed scale (longest side 1000 px), so the number means the same for any photo size."""
    import cv2  # noqa: PLC0415

    h, w = img.shape[:2]
    s = 1000.0 / max(h, w)
    g = cv2.cvtColor(cv2.resize(img, (max(8, round(w * s)), max(8, round(h * s))), interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_LINEAR), cv2.COLOR_BGR2GRAY)
    return float(cv2.Laplacian(g, cv2.CV_64F).var())


def crop_card(img: np.ndarray) -> tuple[np.ndarray, bool, bool]:
    """(card image, found, cut_off). Finds the largest convex four-sided outline covering 15-98 % of the photo and
    straightens it. `cut_off`: two or more corners lie on the photo's edge — part of the card is probably outside.
    When nothing is found the whole photo is returned (found=False): many good photos are already just the card —
    since 6.0.2 the apps upload the picture already cut to the on-screen card frame, so this is the normal case."""
    import cv2  # noqa: PLC0415

    h, w = img.shape[:2]
    s = 600.0 / max(h, w)
    small = cv2.resize(img, (round(w * s), round(h * s)), interpolation=cv2.INTER_AREA) if s < 1 else img
    s = small.shape[1] / w
    grey = cv2.GaussianBlur(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), (5, 5), 0)
    best, best_area = None, 0.0
    total = small.shape[0] * small.shape[1]
    for lo, hi in ((30, 100), (60, 180)):
        edges = cv2.dilate(cv2.Canny(grey, lo, hi), np.ones((3, 3), np.uint8), iterations=2)
        contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for c in sorted(contours, key=cv2.contourArea, reverse=True)[:5]:
            area = cv2.contourArea(c)
            if area < 0.25 * total or area > 0.98 * total:  # 0.25: never the portrait or a text block inside the card
                continue
            quad = cv2.approxPolyDP(c, 0.03 * cv2.arcLength(c, True), True)
            if len(quad) == 4 and cv2.isContourConvex(quad) and area > best_area:
                best, best_area = quad.reshape(4, 2).astype(np.float32) / s, area
    if best is None:
        return img, False, False
    # order: top-left, top-right, bottom-right, bottom-left
    c = best.mean(axis=0)
    ang = np.arctan2(best[:, 1] - c[1], best[:, 0] - c[0])
    q = best[np.argsort(ang)]
    q = np.roll(q, -int(np.argmin(q.sum(axis=1))), axis=0)
    tw = int(max(np.linalg.norm(q[1] - q[0]), np.linalg.norm(q[2] - q[3])))
    th = int(max(np.linalg.norm(q[3] - q[0]), np.linalg.norm(q[2] - q[1])))
    shape = max(tw, th) / max(1, min(tw, th))
    if tw < 100 or th < 100 or not 1.15 < shape < 2.0:  # ID-1 cards are 1.59, passport pages 1.42
        return img, False, False
    margin = 0.012 * max(h, w)
    on_edge = sum(1 for x, y in q if x < margin or y < margin or x > w - margin or y > h - margin)
    out = cv2.warpPerspective(img, cv2.getPerspectiveTransform(q, np.float32([[0, 0], [tw, 0], [tw, th], [0, th]])), (tw, th))
    return out, True, on_edge >= 2


def scale_to(img: np.ndarray, longest: int) -> np.ndarray:
    import cv2  # noqa: PLC0415

    h, w = img.shape[:2]
    s = longest / max(h, w)
    if abs(s - 1) < 0.05:
        return img
    return cv2.resize(img, (round(w * s), round(h * s)), interpolation=cv2.INTER_CUBIC if s > 1 else cv2.INTER_AREA)


def read_lines(img: np.ndarray) -> list[Line]:
    """Text boxes, as read (no ordering)."""
    with _lock:
        result, _ = _engine()(img)
    out = []
    for box, text, score in result or []:
        b = np.asarray(box, dtype=np.float32)
        out.append(Line(str(text).strip(), float(score), float(b[:, 0].min()), float(b[:, 1].min()), float(b[:, 0].max()), float(b[:, 1].max())))
    return [ln for ln in out if ln.text]


def rows(lines: list[Line]) -> list[Line]:
    """Boxes on the same text row merged left to right (an MRZ line often comes back in two or three pieces);
    rows top to bottom."""
    out: list[list[Line]] = []
    for ln in sorted(lines, key=lambda z: z.cy):
        for row in out:
            ref = row[0]
            if abs(ln.cy - ref.cy) < 0.5 * min(ln.h, ref.h) and 0.6 < (ln.h / max(ref.h, 1e-6)) < 1.7:
                row.append(ln)
                break
        else:
            out.append([ln])
    merged = []
    for row in out:
        row.sort(key=lambda z: z.x0)
        merged.append(Line(" ".join(z.text for z in row), min(z.score for z in row), row[0].x0, min(z.y0 for z in row),
                           row[-1].x1, max(z.y1 for z in row), tuple(z.text for z in row)))
    merged.sort(key=lambda z: z.cy)
    return merged


def read_card(img: np.ndarray, longest: int = 1400) -> tuple[list[Line], np.ndarray]:
    """read_boxes with the boxes of one text row merged (what an MRZ needs). Returns (rows, the image that was read)."""
    lines, work = read_boxes(img, longest)
    return rows(lines), work


def read_boxes(img: np.ndarray, longest: int = 1400) -> tuple[list[Line], np.ndarray]:
    """OCR of a card photo at a working size; if the text runs vertically (photo taken sideways) it is turned and
    read again. Returns (the text boxes as read — what positional reading needs, 7.1 — and the image that was read)."""
    import cv2  # noqa: PLC0415

    work = scale_to(img, longest)
    lines = read_lines(work)
    tall = sum(1 for ln in lines if ln.h > 1.5 * (ln.x1 - ln.x0) and len(ln.text) >= 4)
    if lines and tall > len(lines) / 2:
        for code in (cv2.ROTATE_90_CLOCKWISE, cv2.ROTATE_90_COUNTERCLOCKWISE):
            turned = cv2.rotate(work, code)
            again = read_lines(turned)
            if sum(len(z.text) for z in again) > 1.3 * sum(len(z.text) for z in lines):
                work, lines = turned, again
                break
    return lines, work
