#!/usr/bin/env python3
"""
THE ONE CHECK THAT NEEDS A MAC.

`Hey/Resources/PhoneDetector.mlpackage` was converted from `Hey/Resources/phone_detector.onnx` in a Linux sandbox
(tools/coreml/1-onnx-to-torch.py -> 2-torch-to-coreml.py). Everything that can be proven without running Core ML was
proven there:
  * the PyTorch graph in between reproduces onnxruntime to 6.3e-07 on class scores and 4.8e-07 on box coordinates
    (1-onnx-to-torch.py prints the table);
  * all 64 conv weight tensors in the .mlpackage equal the matching ONNX initialisers to within float16 rounding, and
    the MIL op graph maps 1:1 onto the ONNX graph (3-verify-weights.py).

What could NOT be done there: EXECUTING the .mlpackage. coremltools' `predict` needs Apple's Core ML runtime
(`libcoremlpython`), which exists only on macOS. So the end-to-end numbers — Core ML in, Core ML out, against
onnxruntime — have to be measured here, once, on a Mac.

    python3 -m pip install coremltools onnx onnxruntime pillow numpy
    python3 tools/coreml/verify_on_mac.py            # add a folder of JPEGs as argv[1] to use real photos

PASS means: for every image, the highest "phone" score and the highest "face" score agree with onnxruntime to well
inside the thresholds the app compares against (phone >= 0.45, face >= 0.40), and no image crosses a threshold in one
engine but not the other. That last line is the one that matters: a disagreement there would change what the viewer
does.
"""
import glob
import sys

import numpy as np

S = 320
PHONE_THRESHOLD = 0.45   # PhoneDetector.phoneThreshold
FACE_THRESHOLD = 0.40    # PhoneDetector.faceThreshold (the YOLO's own face class; the app uses Vision for faces)
ONNX = "Hey/Resources/phone_detector.onnx"
PKG = "Hey/Resources/PhoneDetector.mlpackage"


def inputs(folder=None):
    """(name, planar float32 RGB/255 for ONNX, PIL image for Core ML) — the same pixels into both engines."""
    from PIL import Image
    out = []
    if folder:
        for f in sorted(glob.glob(f"{folder}/**/*.jpg", recursive=True))[:24]:
            im = Image.open(f).convert("RGB").resize((S, S), Image.BILINEAR)
            a = np.asarray(im, dtype=np.float32) / 255.0
            out.append((f.split("/")[-1], a.transpose(2, 0, 1)[None].copy(), im))
    if not out:
        rng = np.random.default_rng(7)
        for name, arr in [
            ("zeros", np.zeros((S, S, 3), np.float32)),
            ("ones", np.ones((S, S, 3), np.float32)),
            ("noise", rng.random((S, S, 3)).astype(np.float32)),
        ]:
            im = Image.fromarray((arr * 255).astype(np.uint8))
            out.append((name, arr.transpose(2, 0, 1)[None].copy(), im))
        print("no image folder given: using synthetic inputs only — pass a folder of JPEGs for a real check")
    return out


def main():
    import coremltools as ct
    import onnxruntime as ort

    sess = ort.InferenceSession(ONNX, providers=["CPUExecutionProvider"])
    iname, oname = sess.get_inputs()[0].name, sess.get_outputs()[0].name
    ml = ct.models.MLModel(PKG)                      # loads the real Core ML runtime: macOS only
    ml_out = ml._spec.description.output[0].name

    def best(a, cls):
        row = a[0, 4 + cls]
        i = int(row.argmax())
        return float(row[i]), a[0, 0:4, i] / S

    worst_score = worst_box = 0.0
    crossings = 0
    rows = inputs(sys.argv[1] if len(sys.argv) > 1 else None)
    print(f"{'input':28s} {'phone onnx/coreml':>26s} {'face onnx/coreml':>26s}  verdicts")
    for name, x, im in rows:
        o = sess.run([oname], {iname: x})[0]
        c = np.asarray(ml.predict({"image": im})[ml_out], dtype=np.float32)
        assert c.shape == o.shape == (1, 6, 2100), (o.shape, c.shape)
        po, pb = best(o, 0); pc, pbc = best(c, 0)
        fo, fb = best(o, 1); fc, fbc = best(c, 1)
        worst_score = max(worst_score, abs(po - pc), abs(fo - fc))
        worst_box = max(worst_box, float(np.max(np.abs(pb - pbc))), float(np.max(np.abs(fb - fbc))))
        same = ((po >= PHONE_THRESHOLD) == (pc >= PHONE_THRESHOLD)
                and (fo >= FACE_THRESHOLD) == (fc >= FACE_THRESHOLD))
        crossings += (not same)
        print(f"{name:28s} {po:12.6f}/{pc:<12.6f} {fo:12.6f}/{fc:<12.6f}  "
              f"{'same' if same else 'DIFFERENT — the viewer would behave differently'}")

    print(f"\nimages: {len(rows)}")
    print(f"worst class-score difference : {worst_score:.3e}")
    print(f"worst box coord difference   : {worst_box:.3e} (fraction of the frame)")
    print(f"threshold crossings differing: {crossings}")
    ok = crossings == 0 and worst_score < 5e-3
    print("\nPASS — the Core ML model behaves like the ONNX one" if ok else
          "\nFAIL — re-run the conversion, or keep ONNX Runtime on Android/web as the reference")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
