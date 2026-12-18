# The view-once phone detector, as a Core ML model (7.3 A)

`Hey/Resources/PhoneDetector.mlpackage` is the trained YOLOv8n room-check model (classes `0 = phone`, `1 = face`,
320 × 320) in Core ML form. Xcode compiles it into `PhoneDetector.mlmodelc` inside the app, so **nothing is
downloaded for it — not at build time, not ever.** That is the point: ONNX Runtime was dropped in 6.0.3 because
Xcode could not fetch `microsoft/onnxruntime-swift-package-manager` on the owner's Mac, and re-adding any Swift
package is not an option.

It was converted from `Hey/Resources/phone_detector.onnx`, byte-identical to Android's
`app/src/main/assets/phone_detector.onnx` and the web's `web/models/phone_detector.onnx`
(`md5 06ea569b26a7b2a632d3ceca2dddb2ed`), so all three platforms run the same trained weights.

| | |
|---|---|
| input | `image`, 320 × 320 RGB `CVPixelBuffer`, scaled 1/255 |
| output | `output0`, float32 `[1, 6, 2100]` — rows 0…3 `cx, cy, w, h` in 0…320, row 4 phone, row 5 face |
| size | 6.2 MB (float16 weights) vs 12.9 MB for the ONNX |
| minimum | iOS 16 (`mlprogram`, spec version 7) |

`VNCoreMLRequest` with `imageCropAndScaleOption = .scaleFill` reproduces the ONNX path's **stretch** to 320 × 320
(no letterbox), so a box's fractions are the whole frame's fractions, exactly as on Android.

The app does **not** use row 5: `PhoneDetector.swift` takes the face box from Vision's
`VNDetectFaceRectanglesRequest` instead, which is better at faces and needs no model file — so the face rule keeps
working even if this package ever fails to load.

## Redoing the conversion

Needs Linux or macOS with Python 3.11+, and `torch` only for the middle step. coremltools has had no ONNX converter
since v6, so the route is ONNX → PyTorch → TorchScript → Core ML.

```bash
python3 -m pip install coremltools onnx onnxruntime onnx2torch torch pillow numpy
cd tools/coreml
mkdir -p out images                      # put a few hundred JPEGs in images/<person>/<photo>.jpg (LFW works)
python3 1-onnx-to-torch.py               # ONNX -> PyTorch, prints the agreement table, writes out/phone_detector.ts
python3 2-torch-to-coreml.py             # TorchScript -> out/PhoneDetector.mlpackage
python3 3-verify-weights.py              # every conv weight + the op graph against the ONNX
cp -r out/PhoneDetector.mlpackage ../../Hey/Resources/
```

`1-onnx-to-torch.py` documents two compatibility shims (Resize/Split registered for opset 13, `allowzero=1` dropped
from the five Reshape nodes) and asserts that each is a no-op for this model before using it.

## What was measured, and where

Measured in the Linux sandbox, with the shipped `phone_detector.onnx` as the baseline:

| check | result |
|---|---|
| PyTorch vs onnxruntime, worst class score (12 inputs: 8 real faces + 4 synthetic) | `6.26e-07` |
| PyTorch vs onnxruntime, worst box coordinate (fraction of the frame) | `4.77e-07` |
| PyTorch vs onnxruntime, worst raw element (box rows are in 0…320 **pixels**) | `1.48e-03` |
| `.mlpackage` conv weight tensors matching an ONNX initialiser within float16 rounding | `64 / 64` |
| MIL op graph vs ONNX graph | 1:1 (64 conv = 64 Conv; 57 sigmoid·mul pairs fused into `silu`; 2 `upsample_nearest_neighbor` = 2 Resize) |

**Still to measure, on a Mac:** Core ML cannot be *executed* off macOS — coremltools' `predict` needs
`libcoremlpython`. So run

```bash
python3 tools/coreml/verify_on_mac.py path/to/jpegs
```

once on a Mac. It compares Core ML against onnxruntime image by image and fails if any image crosses the
`phone >= 0.45` / `face >= 0.40` threshold in one engine but not the other — the only difference that would change
what the viewer does.
