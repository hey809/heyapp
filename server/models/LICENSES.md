# Models used for verification — sources, licences, checksums

Every model here may be used commercially. Nothing from InsightFace (buffalo / antelope), nothing "research only" or
"non-commercial". Check a file with `certutil -hashfile <file> SHA256` (Windows) or `sha256sum <file>`.

## Shipped in this folder

| File | What it does | Size | Licence | SHA-256 |
|---|---|---|---|---|
| `face_detection_yunet_2026may.onnx` | YuNet: face detection + 5 landmarks | 229,738 B | MIT | `ebafce4e3c118d6554634be5c27ab333b4c047a9a8c3faf1d7cf93101c22f0f0` |
| `face_recognition_sface_2021dec.onnx` | SFace: 128-d face embedding | 38,696,353 B | Apache-2.0 | `0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79` |
| `minifasnet_v2_2.7_80x80.onnx` | MiniFASNetV2: passive anti-spoofing | 1,743,495 B | Apache-2.0 | `fbac1f5cfa6d2072099fb5d575ac0635eb48b8591dfbcf0835247faaf1602c87` |
| `minifasnet_v1se_4.0_80x80.onnx` | MiniFASNetV1SE: passive anti-spoofing | 1,742,663 B | Apache-2.0 | `4830dae96b69050bb513d5f4ee48cb1bbb4a3809fe169effddd19dbd28eeb1fb` |

### YuNet — MIT
- Source: OpenCV Zoo, `https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet`
  (downloaded from `https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/face_detection_yunet/face_detection_yunet_2026may.onnx`).
- The SHA-256 above equals the `oid sha256` in the repository's Git LFS pointer for that file.
- Copyright (c) 2020 Shiqi Yu. Licence text: `licenses/YuNet-LICENSE-MIT.txt`.
- The 2026 file is the 2023 model re-exported with a free input size, which OpenCV 5 needs.

### SFace — Apache-2.0
- Source: OpenCV Zoo, `https://github.com/opencv/opencv_zoo/tree/main/models/face_recognition_sface`
  (downloaded from `https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/face_recognition_sface/face_recognition_sface_2021dec.onnx`).
- The SHA-256 above equals the `oid sha256` in the repository's Git LFS pointer.
- Contributed by Yaoyao Zhong (SFace: Sigmoid-Constrained Hypersphere Loss, MobileFaceNet backbone), ONNX conversion by
  Chengrui Wang. Licence text: `licenses/SFace-LICENSE-Apache-2.0.txt`.
- Note for a legal review: the licence covers the model file. Like most face models it was trained on a public
  face dataset collected from the web; the licence of the model says nothing about that data. If an acquirer's counsel
  asks, this is the question to look at (see VERIFICATION.md, "Open risks").

### MiniFASNet — Apache-2.0
- Source: Minivision, `https://github.com/minivision-ai/Silent-Face-Anti-Spoofing` (Apache-2.0),
  weights `resources/anti_spoof_models/2.7_80x80_MiniFASNetV2.pth` and `4_0_0_80x80_MiniFASNetV1SE.pth`.
- SHA-256 of the upstream PyTorch files we converted:
  `2.7_80x80_MiniFASNetV2.pth` = `a5eb02e1843f19b5386b953cc4c9f011c3f985d0ee2bb9819eea9a142099bec0`,
  `4_0_0_80x80_MiniFASNetV1SE.pth` = `84ee1d37d96894d5e82de5a57df044ef80a58be2b218b5ed7cdfd875ec2f5990`.
- **We converted them to ONNX ourselves** (that is a modification in the sense of the licence, hereby stated):
  `tools/convert_minifasnet.py`, PyTorch 2.15, opset 13, weights unchanged. Checked after conversion: largest
  difference between PyTorch and ONNX outputs 5e-6; the three sample images in the upstream repository classify as
  upstream says (two fakes rejected, one real accepted).
- Licence text: `licenses/MiniFASNet-LICENSE-Apache-2.0.txt`.

## Installed with a Python package (not in this folder)

| Package | Models inside the wheel | Licence | SHA-256 |
|---|---|---|---|
| `rapidocr-onnxruntime` 1.2.3 | `ch_PP-OCRv3_det_infer.onnx` (text detection, 2,432,880 B) | Apache-2.0 | `3439588c030faea393a54515f51e983d8e155b19a2e8aba7891934c1cf0de526` |
| | `ch_PP-OCRv3_rec_infer.onnx` (text recognition, 10,690,752 B) | Apache-2.0 | `897a3ededb38fee0dae2c1ccee38241f37df202c9509e3abca02e9217c5ee615` |
| | `ch_ppocr_mobile_v2.0_cls_infer.onnx` (text direction, 585,532 B) | Apache-2.0 | `e47acedf663230f8863ff1ab0e64dd2d82b838fceb5957146dab185a89d6215c` |

RapidOCR (`https://github.com/RapidAI/RapidOCR`, Apache-2.0) packages the PP-OCR models of PaddleOCR
(`https://github.com/PaddlePaddle/PaddleOCR`, Apache-2.0) converted to ONNX. The hashes are of the files in the wheel
as installed from PyPI when 6.0 was built.

## Libraries added in 6.0 (all permissive)

| Package | Use | Licence |
|---|---|---|
| opencv-python 5.1.0.95 | image work, runs YuNet and SFace | Apache-2.0 |
| onnxruntime 1.32.0 | runs MiniFASNet and the OCR models | MIT |
| rapidocr-onnxruntime 1.2.3 (+ pyclipper MIT, shapely BSD-3, PyYAML MIT, six MIT) | OCR | Apache-2.0 |
| zxing-cpp 3.2.0 | QR codes | Apache-2.0 |
| Pillow 13.0.0 | JPEG / JPEG 2000 decoding | MIT-CMU |
| numpy | arrays | BSD-3-Clause |
| anyascii 0.3.3 | transliteration for name matching | ISC |

`Unidecode` was considered for transliteration and **not used: it is GPL**. `anyascii` does the same job under ISC.

## Not included, on purpose
- UIDAI's certificate for Aadhaar QR signatures: the operator downloads it from UIDAI's official website
  (`AADHAAR_CERT_PATH`). It is theirs to publish, not ours to redistribute.
- No face images, no ID images, no datasets. The evaluation in `verifytests/` used LFW, fetched at evaluation time and
  not shipped.
