"""Night 5, A5: what the verification endpoints will decode (app/verify/face.py decode_image).

The attack: a file of a few kilobytes that claims a huge canvas. decode_image opened it with every decoder Pillow
has, decoded ALL of it, converted it to RGB, and only then looked at its size. Measured on this code before the fix
(/tmp/n5/A5/bomb_probe.py): a 17 KB 1-bit PNG of 12000 x 12000 cost 0.4 s and 690 MB of memory, per call. 17 KB fits
the 60 KB limit of POST /api/verify/face/pose, which needs no consent, books no attempt and can be called 600 times a
session, two at a time: one signed-in account could push a small server out of memory.

Now the header is read first (Pillow reads only the header on open): the format must be one a phone camera makes, and
the canvas must be within MAX_IMAGE_PIXELS, before a single pixel is decoded. All synthetic images, drawn here."""

import io

import numpy as np
import pytest
from PIL import Image
from test_two_phones import sign_in

from app.verify import face, pipeline

CONSENT = {"version": "2026-11"}


def _bytes(im: Image.Image, fmt: str, **kw) -> bytes:
    b = io.BytesIO()
    im.save(b, fmt, **kw)
    return b.getvalue()


def _picture(size=(640, 480), mode="RGB") -> Image.Image:
    rng = np.random.default_rng(5)
    arr = rng.integers(0, 255, size=(size[1], size[0], 3), dtype=np.uint8)
    return Image.fromarray(arr, "RGB").convert(mode)


# ---- the bomb -----------------------------------------------------------------------------------------------------

def test_a_tiny_file_with_a_huge_canvas_is_refused_before_it_is_decoded(monkeypatch):
    bomb = _bytes(Image.new("1", (6000, 6000)), "PNG", optimize=True)  # 36 million pixels in a few kilobytes
    assert len(bomb) < 60 * 1024, "small enough for a pose frame"
    from PIL import ImageFile

    loaded = []
    real_load = ImageFile.ImageFile.load
    monkeypatch.setattr(ImageFile.ImageFile, "load", lambda self, *a, **k: loaded.append(self.size) or real_load(self, *a, **k))
    with pytest.raises(face.BadImage):
        face.decode_image(bomb, 320)
    assert loaded == [], "the pixels were decoded before the size was looked at"


def test_the_pixel_limit_is_generous_for_phone_photos_and_small_enough_to_be_safe():
    assert 16_000_000 <= face.MAX_IMAGE_PIXELS <= 40_000_000  # a 16 MP camera photo passes; 3 copies of RGB stay well under 500 MB
    ok = _bytes(Image.new("L", (4000, 3000), 128), "JPEG", quality=30)  # 12 MP, what a phone camera makes
    assert face.decode_image(ok, 2000).shape == (1500, 2000, 3)


def test_the_limit_follows_what_the_call_is_for():
    """A guidance frame is 320 px by contract and runs unmetered a few times a second, so it gets a much smaller
    canvas than an ID photo: at most 6 times the side it will be scaled to."""
    big_for_a_pose = _bytes(Image.new("1", (2400, 2400)), "PNG", optimize=True)  # 5.8 MP in under 2 KB
    with pytest.raises(face.BadImage):
        face.decode_image(big_for_a_pose, 320)
    assert face.decode_image(big_for_a_pose, 2000).shape == (2000, 2000, 3)  # fine as an ID photo
    assert face.decode_image(_bytes(Image.new("L", (1280, 960), 90), "JPEG"), 320).shape == (240, 320, 3)  # an over-sized preview still works


def test_the_longest_side_limit_still_holds():
    strip = _bytes(Image.new("L", (12500, 40), 128), "PNG")  # few pixels, absurdly long
    with pytest.raises(face.BadImage):
        face.decode_image(strip, 2000)
    with pytest.raises(face.BadImage):
        face.decode_image(_bytes(Image.new("RGB", (20, 20)), "PNG"), 320)  # and too small is still too small


# ---- formats ------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("fmt", ["GIF", "BMP", "TIFF", "ICO", "PPM", "TGA", "PCX"])
def test_only_camera_formats_are_decoded(fmt):
    """The contract says JPEG. Every other decoder Pillow ships is attack surface nobody needs here (and an ID photo
    kept for the operator is served to the browser as image/jpeg)."""
    data = _bytes(_picture((128, 128), "P" if fmt == "GIF" else "RGB"), fmt)
    with pytest.raises(face.BadImage):
        face.decode_image(data, 320)


@pytest.mark.parametrize("fmt,mode", [("JPEG", "RGB"), ("JPEG", "L"), ("JPEG", "CMYK"), ("PNG", "RGB"), ("PNG", "RGBA"),
                                      ("PNG", "P"), ("PNG", "LA"), ("WEBP", "RGB"), ("MPO", "RGB")])
def test_what_phones_send_still_decodes(fmt, mode):
    im = _picture((640, 480), mode)
    data = _bytes(im, fmt, **({"save_all": True, "append_images": [im]} if fmt == "MPO" else {}))
    out = face.decode_image(data, 320)
    assert out.shape == (240, 320, 3) and out.dtype == np.uint8


def test_exif_orientation_is_still_applied():
    im = _picture((640, 480))
    exif = Image.Exif()
    exif[0x0112] = 6  # the camera was held upright: rotate 90 degrees to show it
    out = face.decode_image(_bytes(im, "JPEG", exif=exif), 2000)
    assert out.shape[:2] == (640, 480)


def test_rubbish_and_truncated_files_are_bad_images_not_errors():
    good = _bytes(_picture(), "JPEG")
    for data in (b"", b"not an image", good[: len(good) // 2], b"\x89PNG\r\n\x1a\n" + b"\0" * 64, good[:2] + b"\xff" * 4000):
        with pytest.raises(face.BadImage):
            face.decode_image(data, 320)


# ---- through the API ------------------------------------------------------------------------------------------------

def test_a_bomb_sent_as_a_pose_frame_is_a_400_and_nothing_is_decoded(client, monkeypatch):
    h = sign_in(client, "+919055000001", "N5a5 Bomb", "n5a5_bomb", verify_all=False)
    assert client.post("/api/verify/consent", json=CONSENT, headers=h).status_code == 200
    s = client.post("/api/verify/face/start", headers=h).json()
    bomb = _bytes(Image.new("1", (6000, 6000)), "PNG", optimize=True)
    seen = []
    monkeypatch.setattr(face, "detect", lambda *a, **k: seen.append(1) or [])
    r = client.post("/api/verify/face/pose", data={"session_id": s["session_id"], "step": "front"},
                    files={"frame": ("f.jpg", bomb, "image/jpeg")}, headers=h)
    assert r.status_code == 400 and r.json()["detail"] == "The frame must be a JPEG image.", r.text
    assert seen == []


def test_the_id_check_and_the_face_check_refuse_it_the_same_way():
    bomb = _bytes(Image.new("1", (6000, 6000)), "PNG", optimize=True)
    with pytest.raises(pipeline.BadUpload):
        pipeline.run_id(bomb, None, "auto", "Anna Eriksson", np.ones(128, np.float32))
    with pytest.raises(pipeline.BadUpload):
        pipeline.run_face([bomb], ["front"], ["front", "turn_left", "turn_right", "nod"])
