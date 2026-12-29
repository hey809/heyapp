"""Faces: YuNet detection + 5 landmarks, quality, SFace embeddings, MiniFASNet passive anti-spoof.

Models are loaded lazily, once per worker thread (cv2 objects aren't thread-safe; ONNX Runtime sessions are shared).
All thresholds here were chosen from measurements recorded in VERIFICATION.md (LFW, 6,000 pairs) — see there before
changing one.

Landmark order (YuNet): 0 right eye, 1 left eye, 2 nose tip, 3 right mouth corner, 4 left mouth corner — "right" is
the person's right, i.e. the LEFT side of an unmirrored image."""

from __future__ import annotations

import hashlib
import io
import threading
from dataclasses import dataclass, field
from functools import lru_cache

import numpy as np

from ..config import settings

YUNET = "face_detection_yunet_2026may.onnx"
SFACE = "face_recognition_sface_2021dec.onnx"
FAS = (("minifasnet_v2_2.7_80x80.onnx", 2.7), ("minifasnet_v1se_4.0_80x80.onnx", 4.0))

# ---- thresholds (VERIFICATION.md §Thresholds) -----------------------------------------------------------------
DET_SCORE = 0.7            # YuNet confidence for a face to count
MIN_FACE_FRAC = 0.20       # face box short side / image short side  -> "Move closer"
MIN_FACE_PX = 80           # ... and in pixels (SFace wants 112x112; below ~80 px embeddings degrade)
MIN_BRIGHTNESS = 45.0      # mean grey of the face box (0-255)       -> "More light needed"
MAX_BRIGHTNESS = 235.0
MIN_SHARPNESS = 25.0       # Laplacian variance of the aligned 112x112 crop -> "Hold still"
SECOND_FACE_FRAC = 0.45    # another face at least this big (relative to the main one) -> "Only one face please"
# SFace cosine similarity. OpenCV's own recommended threshold is 0.363. Ours, from LFW (VERIFICATION.md):
MATCH_SELFIE = 0.42        # live selfie vs the enrolled template (same-domain re-check)
MATCH_ID = 0.40            # ID portrait vs the enrolled template: >= this is a match ...
REVIEW_ID = 0.38           # ... between REVIEW_ID and MATCH_ID a human looks; below is a mismatch.
#                            7.2: raised from 0.30 at the owner's decision (8 Dec 2026) so that no different-person
#                            pair measured on LFW (3000 pairs, highest 0.378) can be auto-verified. Costs about one
#                            point of genuine acceptance (99.2% -> 98.3%); those users retry or go to review.
#                            Day 4: MATCH_ID / REVIEW_ID no longer decide an ID check. The owner asked for a light
#                            face check on the ID ("most of us won't look like our ID photo"), so the one face rule
#                            there is ID_FACE_FLOOR below; they stay as reference points for the docs and eval scripts.
ID_FACE_FLOOR = settings.verify_id_face_floor  # ID portrait vs the live face: below = clearly another person (0.30)
SAME_PERSON_FRAMES = 0.30  # every challenge frame vs the front frames (turned heads score lower)
SPOOF_MIN_REAL = 0.50      # mean MiniFASNet "real" probability over the front frames


@dataclass
class Face:
    box: tuple[float, float, float, float]  # x, y, w, h
    lm: np.ndarray  # 5x2
    score: float
    raw: np.ndarray = field(repr=False, default=None)  # the YuNet row, for alignCrop


@dataclass
class FrameObs:
    """Everything the liveness / matching logic needs to know about one frame (no pixels)."""

    issue: str | None = None  # user-facing reason when the frame is unusable
    n_faces: int = 0
    size_frac: float = 0.0
    brightness: float = 0.0
    sharpness: float = 0.0
    yaw: float = 0.0    # affine nose coordinate along the eye axis (see pose())
    pitch: float = 0.0  # affine nose coordinate along the eye-mid -> mouth-mid axis
    aspect: float = 0.0  # eye distance / eye-to-mouth distance: shrinks when a FLAT picture is turned (foreshortening)
    embedding: np.ndarray | None = field(repr=False, default=None)
    thumb: np.ndarray | None = field(repr=False, default=None)  # 32x32 grey of the face, for replay detection
    digest: str = ""
    real: float | None = None  # passive anti-spoof "real" probability (None = not computed / model missing)

    @property
    def quality(self) -> float:
        """0..1: how comfortably the frame clears the size / light / sharpness gates."""
        if self.n_faces == 0:
            return 0.0
        size = min(1.0, self.size_frac / (2 * MIN_FACE_FRAC))
        sharp = min(1.0, self.sharpness / (4 * MIN_SHARPNESS))
        mid = 1.0 - min(1.0, abs(self.brightness - 130.0) / 110.0)
        return round(float(0.4 * sharp + 0.3 * size + 0.3 * mid), 3)


class ModelsMissing(RuntimeError):
    pass


_local = threading.local()
_fas_lock = threading.Lock()


def _model_path(name: str) -> str:
    p = settings.models_dir / name
    if not p.is_file():
        raise ModelsMissing(f"Model file missing: {p}")
    return str(p)


def _cv2():
    import cv2  # noqa: PLC0415

    return cv2


def _detector():
    d = getattr(_local, "det", None)
    if d is None:
        d = _cv2().FaceDetectorYN.create(_model_path(YUNET), "", (320, 320), 0.5, 0.3, 500)
        _local.det = d
    return d


def _recogniser():
    r = getattr(_local, "rec", None)
    if r is None:
        r = _cv2().FaceRecognizerSF.create(_model_path(SFACE), "")
        _local.rec = r
    return r


@lru_cache(maxsize=1)
def _fas_sessions():
    """ONNX Runtime sessions of the two MiniFASNet nets, or () when the files aren't there (passive check skipped)."""
    import onnxruntime as ort  # noqa: PLC0415

    out = []
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 1
    for name, scale in FAS:
        p = settings.models_dir / name
        if not p.is_file():
            return ()
        out.append((ort.InferenceSession(str(p), sess_options=opts, providers=["CPUExecutionProvider"]), scale))
    return tuple(out)


def warm_up() -> None:
    _detector(), _recogniser(), _fas_sessions()


# ---- images ---------------------------------------------------------------------------------------------------

class BadImage(ValueError):
    pass


# Night 5 (A5): what may be decoded at all, checked on the file HEADER before any pixel is decoded. A 17 KB 1-bit PNG
# claiming 12000 x 12000 used to cost 690 MB and 0.4 s per call (decoded, converted to RGB, and only then measured),
# and it fits a 60 KB /face/pose frame. The contract says JPEG (Pillow's JPEG opener also reads MPO, the JPEG some
# cameras write); PNG and WebP are what else a phone can plausibly send. Every other decoder Pillow ships is attack
# surface nobody needs here.
IMAGE_FORMATS = ("JPEG", "PNG", "WEBP")
MAX_IMAGE_PIXELS = 25_000_000  # a 24 MP camera photo still decodes; the apps send 2000 px (4 MP) at most
MAX_OVERSIZE = 6  # ... and never more than this many times the side the picture is scaled to (a 320 px pose frame: 3.7 MP)


def decode_image(data: bytes, max_side: int = 2000) -> np.ndarray:
    """JPEG/PNG bytes -> BGR array, EXIF orientation applied, longest side capped. Raises BadImage."""
    from PIL import Image, ImageOps  # noqa: PLC0415

    try:
        im = Image.open(io.BytesIO(data), formats=IMAGE_FORMATS)  # reads the header only
        if max(im.size) > 12000 or im.size[0] * im.size[1] > min(MAX_IMAGE_PIXELS, (MAX_OVERSIZE * max_side) ** 2):
            raise BadImage("bad size")
        im.load()
        im = ImageOps.exif_transpose(im).convert("RGB")
    except Exception as e:  # noqa: BLE001
        raise BadImage("not an image") from e
    if min(im.size) < 32 or max(im.size) > 12000:
        raise BadImage("bad size")
    if max(im.size) > max_side:
        im.thumbnail((max_side, max_side))
    return np.ascontiguousarray(np.asarray(im)[:, :, ::-1])


SELFIE_DETECT_SIDE = 320  # see analyse()


def detect(img: np.ndarray, min_score: float = DET_SCORE, max_side: int = 640) -> list[Face]:
    """Faces, largest first. YuNet finds faces of roughly 10-300 px, so big images are scaled down for detection."""
    cv2 = _cv2()
    h, w = img.shape[:2]
    scale = min(1.0, float(max_side) / max(h, w))
    small = cv2.resize(img, (max(32, round(w * scale)), max(32, round(h * scale))), interpolation=cv2.INTER_AREA) if scale < 1.0 else img
    det = _detector()
    det.setInputSize((small.shape[1], small.shape[0]))
    _, rows = det.detect(small)
    faces = []
    for row in rows if rows is not None else []:
        if float(row[14]) < min_score:
            continue
        r = row.astype(np.float32).copy()
        r[:14] /= scale
        faces.append(Face(box=tuple(float(v) for v in r[:4]), lm=r[4:14].reshape(5, 2).copy(), score=float(r[14]), raw=r))
    faces.sort(key=lambda f: f.box[2] * f.box[3], reverse=True)
    return faces


def aligned(img: np.ndarray, face: Face) -> np.ndarray:
    return _recogniser().alignCrop(img, face.raw.reshape(1, -1))


def embed(img: np.ndarray, face: Face, crop: np.ndarray | None = None) -> np.ndarray:
    """L2-normalised 128-d SFace embedding."""
    crop = aligned(img, face) if crop is None else crop
    v = _recogniser().feature(crop).reshape(-1).astype(np.float32)
    return v / (np.linalg.norm(v) + 1e-9)


def cosine(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.dot(a, b) / ((np.linalg.norm(a) * np.linalg.norm(b)) + 1e-9))


def mean_embedding(vectors: list[np.ndarray]) -> np.ndarray:
    m = np.mean(np.stack(vectors), axis=0)
    return (m / (np.linalg.norm(m) + 1e-9)).astype(np.float32)


def pose(lm: np.ndarray) -> tuple[float, float]:
    """(yaw, pitch) as the AFFINE coordinates of the nose tip in the frame spanned by
    e1 = left eye - right eye and e2 = mouth centre - eye centre, origin at the eye centre.

    Why affine coordinates: a flat picture of a face (a print, a phone screen) that is tilted or turned in front of the
    camera undergoes, to a good approximation, an affine map — and affine coordinates don't change under affine maps.
    A real head is not flat: the nose tip sticks out ~2-3 cm, so turning the head moves it along e1 (yaw) and nodding
    moves it along e2 (pitch). So these two numbers move for a live head and stay put for a photo.
    Frontal face: yaw ~ 0, pitch ~ 0.55-0.65. yaw > 0 = nose towards the person's left eye."""
    re, le, nose, rm, lmo = (lm[i].astype(np.float64) for i in range(5))
    origin = (re + le) / 2
    e1 = le - re
    e2 = (rm + lmo) / 2 - origin
    m = np.array([[e1[0], e2[0]], [e1[1], e2[1]]])
    if abs(np.linalg.det(m)) < 1e-6:
        return 0.0, 0.0
    u, v = np.linalg.solve(m, nose - origin)
    return float(u), float(v)


def spoof_real_prob(img: np.ndarray, face: Face) -> float | None:
    """Mean "real" probability of the two MiniFASNet nets (upstream sums both softmaxes; class 1 = real)."""
    sessions = _fas_sessions()
    if not sessions:
        return None
    cv2 = _cv2()
    h, w = img.shape[:2]
    x, y, bw, bh = face.box
    total = 0.0
    for sess, scale in sessions:
        s = min((h - 1) / bh, (w - 1) / bw, scale)
        nw, nh = bw * s, bh * s
        cx, cy = x + bw / 2, y + bh / 2
        left, top, right, bottom = cx - nw / 2, cy - nh / 2, cx + nw / 2, cy + nh / 2
        if left < 0:
            right -= left
            left = 0
        if top < 0:
            bottom -= top
            top = 0
        if right > w - 1:
            left -= right - w + 1
            right = w - 1
        if bottom > h - 1:
            top -= bottom - h + 1
            bottom = h - 1
        patch = img[max(0, int(top)): int(bottom) + 1, max(0, int(left)): int(right) + 1]
        if patch.size == 0:
            return None
        blob = cv2.resize(patch, (80, 80)).astype(np.float32).transpose(2, 0, 1)[None]
        with _fas_lock:
            logits = sess.run(None, {"input": blob})[0][0]
        e = np.exp(logits - logits.max())
        total += float(e[1] / e.sum())
    return total / len(sessions)


def analyse(img: np.ndarray, *, spoof: bool = False, data: bytes | None = None, gates: bool = True, light: bool = False) -> FrameObs:
    """One selfie frame -> observations. With gates=True a frame that fails a quality gate gets `issue` set (the
    contract's retry reasons) but is still measured as far as possible."""
    cv2 = _cv2()
    obs = FrameObs(digest=hashlib.sha256(data).hexdigest() if data is not None else "")
    # 6.0.1: a selfie is always measured at ONE scale (longest side 320 px), whatever was uploaded. YuNet is made for
    # faces up to ~300 px; on a 720 px frame a close face is larger than that and its landmarks wander (measured:
    # yaw differed by 0.04 median / 0.11 at the 95th percentile between the 320 px and 720 px version of the same
    # photo — as much as a whole head turn). One scale also makes the live guidance and the final check agree.
    faces = detect(img, max_side=SELFIE_DETECT_SIDE)
    obs.n_faces = len(faces)
    if not faces:
        obs.issue = "Move closer"
        return obs
    f = faces[0]
    x, y, w, h = f.box
    ih, iw = img.shape[:2]
    obs.size_frac = min(w, h) / min(ih, iw)
    x0, y0, x1, y1 = max(0, int(x)), max(0, int(y)), min(iw, int(x + w)), min(ih, int(y + h))
    grey = cv2.cvtColor(img[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY) if x1 > x0 and y1 > y0 else np.zeros((1, 1), np.uint8)
    obs.brightness = float(grey.mean())
    crop = aligned(img, f)
    obs.sharpness = float(cv2.Laplacian(cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var())
    obs.thumb = cv2.resize(grey, (32, 32), interpolation=cv2.INTER_AREA).astype(np.float32)
    obs.yaw, obs.pitch = pose(f.lm)
    lm = f.lm.astype(np.float64)
    obs.aspect = float(np.linalg.norm(lm[1] - lm[0]) / (np.linalg.norm((lm[3] + lm[4]) / 2 - (lm[0] + lm[1]) / 2) + 1e-9))
    if not light:  # light = the live guidance call (/face/pose): geometry and quality only, no embedding
        obs.embedding = embed(img, f, crop)
    if spoof:
        obs.real = spoof_real_prob(img, f)
    if gates:
        if len(faces) > 1 and min(faces[1].box[2:]) >= SECOND_FACE_FRAC * min(w, h):
            obs.issue = "Only one face please"
        elif obs.size_frac < MIN_FACE_FRAC or (min(w, h) < MIN_FACE_PX and not light):
            obs.issue = "Move closer"
        elif obs.brightness < MIN_BRIGHTNESS:
            obs.issue = "More light needed"
        elif obs.sharpness < MIN_SHARPNESS:
            obs.issue = "Hold still"
    return obs


def best_face_embedding(img: np.ndarray, min_px: int = 36) -> tuple[np.ndarray | None, float]:
    """The portrait on an ID card (or the Aadhaar QR photo): the largest face, upscaled when small.
    Returns (embedding or None, face short side in px of the image it was found in)."""
    cv2 = _cv2()
    h, w = img.shape[:2]
    for target in (0, 1000, 1600):  # as is, then upscaled: card portraits are small
        if target and max(h, w) >= target:
            continue
        im = img if not target else cv2.resize(img, None, fx=target / max(h, w), fy=target / max(h, w), interpolation=cv2.INTER_CUBIC)
        faces = detect(im, min_score=0.6)
        if faces and min(faces[0].box[2:]) >= min_px:
            return embed(im, faces[0]), float(min(faces[0].box[2:]))
    return None, 0.0


RETRY_REGIONS = (None, (0.60, 1.0), (0.0, 0.40))  # the whole card, then its right-hand third, then its left-hand
RETRY_DETECT = 0.5  # a lower detector threshold than best_face_embedding's 0.6: this is the last look


def contrast_stretch(img: np.ndarray) -> np.ndarray:
    """A washed-out print brought back: local contrast (CLAHE on the lightness channel) and then the whole range.
    Many Indian cards print the portrait in pale grey ink over a pale security pattern, and the detector needs edges."""
    cv2 = _cv2()
    lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)
    light = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(8, 8)).apply(lab[:, :, 0])
    lo, hi = np.percentile(light, (2.0, 98.0))
    if hi - lo < 24:  # the portrait is a small part of the card: percentiles see only the card, so use what is there
        lo, hi = float(light.min()), float(light.max())
    if hi - lo >= 4:
        light = np.clip((light.astype(np.float32) - lo) * (255.0 / (hi - lo)), 0, 255).astype(np.uint8)
    lab[:, :, 0] = light
    return cv2.cvtColor(lab, cv2.COLOR_LAB2BGR)


def portrait_retry(img: np.ndarray, min_px: int = 36) -> tuple[np.ndarray | None, float]:
    """7.2 (VERIFY-CONTRACT.md A.4): the second, harder look for a card portrait, when best_face_embedding found
    nothing. The card is contrast-stretched, and each region is detected at its own size and at twice it — the whole
    card first, then its right-hand and left-hand third on their own, where a crop makes a tiny portrait three times
    bigger relative to the detector's input. Returns (embedding or None, face short side in px).

    This runs only when no face was found at all, so it costs nothing on a card whose portrait reads normally."""
    cv2 = _cv2()
    stretched = contrast_stretch(img)
    h, w = stretched.shape[:2]
    for span in RETRY_REGIONS:
        region = stretched if span is None else stretched[:, int(w * span[0]):max(int(w * span[1]), int(w * span[0]) + 8)]
        if min(region.shape[:2]) < 32:
            continue
        for scale in (1.0, 2.0):
            im = region if scale == 1.0 else cv2.resize(region, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
            faces = detect(im, min_score=RETRY_DETECT, max_side=max(im.shape[:2]))  # no downscaling: a small face stays findable
            if faces and min(faces[0].box[2:]) >= min_px:
                return embed(im, faces[0]), float(min(faces[0].box[2:]))
    return None, 0.0
