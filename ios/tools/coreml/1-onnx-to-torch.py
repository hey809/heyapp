"""
ONNX -> PyTorch (onnx2torch) -> TorchScript, proving the PyTorch graph reproduces onnxruntime's numbers.

Two compatibility shims are needed because onnx2torch 1.5.15 predates opset 18. BOTH are provably no-ops for THIS
model, and the equivalence is then measured, not assumed:
  1. Resize: registered for opsets 10/11/13 only. This model's two Resize nodes are plain nearest 2x upsamples
     (mode=nearest, nearest_mode=floor, coordinate_transformation_mode=asymmetric, antialias=0,
     keep_aspect_ratio_policy=stretch, scales=[1,1,2,2]); opset 18 adds nothing over 13 for those settings.
  2. Split: registered for opsets 2/11/13. This model's two Split nodes are `axis=1` with a `split` input [64,2],
     and `axis=1, num_outputs=2` with no `split` input. Opset 18 only ADDED `num_outputs`, for exactly the case where
     `split` is absent, and onnx2torch's v13 module then divides the axis by `len(node.output_values)` — which is 2
     here, i.e. the same thing `num_outputs=2` asks for.
  3. Reshape allowzero=1: refused outright by onnx2torch. `allowzero` only changes meaning when the TARGET SHAPE
     CONTAINS A ZERO; this model's five Reshape targets are [1,66,-1] x3, [1,4,16,2100] and [1,4,2100] — no zeros —
     so the attribute is dropped from a working copy (asserted below), never from the shipped file.
"""
import glob, random
import numpy as np, onnx, onnxruntime as ort, torch
from onnx import helper, numpy_helper
from onnx2torch.node_converters.registry import _CONVERTER_REGISTRY, OperationDescription, add_converter

ORIG = "../../Hey/Resources/phone_detector.onnx"
WORK = "./out/pd_for_torch.onnx"
S = 320

# ---- shim 2: drop allowzero, after checking no target shape contains a zero
m = onnx.load(ORIG)
init = {i.name: i for i in m.graph.initializer}
dropped = 0
for n in m.graph.node:
    if n.op_type != "Reshape":
        continue
    for i in n.input:
        if i in init:
            shape = numpy_helper.to_array(init[i]).tolist()
            assert 0 not in shape, f"{n.name} target shape {shape} contains a zero: allowzero DOES matter, stop"
    for k, a in enumerate(list(n.attribute)):
        if a.name == "allowzero":
            n.attribute.remove(a); dropped += 1
onnx.checker.check_model(m)
onnx.save(m, WORK)
print(f"working copy: dropped allowzero from {dropped} Reshape nodes (no target shape had a zero)")

# ---- shims 1 + 2: Resize and Split v18 -> their v13 converters
for _op in ("Resize", "Split"):
    _c = _CONVERTER_REGISTRY[OperationDescription(domain="", operation_type=_op, version=13)]
    add_converter(operation_type=_op, version=18)(_c)
from onnx2torch import convert  # noqa: E402

def test_inputs():
    """Real LFW photos stretched to 320x320 planar RGB/255 — what PhoneDetector.prepare builds — plus synthetics."""
    from PIL import Image
    random.seed(7); np.random.seed(7)
    picked = random.sample(sorted(glob.glob("./images/*/*.jpg")), 8)
    out = []
    for f in picked:
        im = Image.open(f).convert("RGB").resize((S, S), Image.BILINEAR)
        a = np.asarray(im, dtype=np.float32) / 255.0
        out.append((f.split("/")[-1][:30], a.transpose(2, 0, 1)[None].copy()))
    out.append(("synthetic:zeros", np.zeros((1, 3, S, S), np.float32)))
    out.append(("synthetic:ones", np.ones((1, 3, S, S), np.float32)))
    out.append(("synthetic:noise", np.random.rand(1, 3, S, S).astype(np.float32)))
    rect = np.full((1, 3, S, S), 0.55, np.float32); rect[:, :, 90:230, 120:200] = 0.04
    out.append(("synthetic:dark-rect", rect))
    return out

def best(a, cls):
    """What the app reads: the highest score for a class and that box, as fractions of the frame."""
    row = a[0, 4 + cls]; i = int(row.argmax())
    return float(row[i]), a[0, 0:4, i] / S

sess = ort.InferenceSession(ORIG, providers=["CPUExecutionProvider"])   # baseline = the SHIPPED file
iname, oname = sess.get_inputs()[0].name, sess.get_outputs()[0].name
tm = convert(WORK).eval()
print(f"onnx2torch module built (in={iname}, out={oname})\n")

cases = test_inputs()
worst = worst_score = worst_box = 0.0
print(f"{'input':32s} {'max|diff|':>10s}  {'phone ort/torch':>25s}  {'face ort/torch':>25s}")
with torch.no_grad():
    for name, x in cases:
        o = sess.run([oname], {iname: x})[0]
        t = tm(torch.from_numpy(x)).numpy()
        assert o.shape == t.shape == (1, 6, 2100), (o.shape, t.shape)
        d = float(np.max(np.abs(o - t))); worst = max(worst, d)
        po, pb = best(o, 0); pt, pbt = best(t, 0)
        fo, fb = best(o, 1); ft, fbt = best(t, 1)
        worst_score = max(worst_score, abs(po - pt), abs(fo - ft))
        worst_box = max(worst_box, float(np.max(np.abs(pb - pbt))), float(np.max(np.abs(fb - fbt))))
        print(f"{name:32s} {d:10.3e}  {po:12.6f}/{pt:<12.6f}  {fo:12.6f}/{ft:<12.6f}")
print(f"\nover {len(cases)} inputs: worst elementwise {worst:.3e} | worst class score {worst_score:.3e} "
      f"| worst box coord (frame fraction) {worst_box:.3e}")
# The raw tensor holds box coordinates in 0...320 PIXELS, so a 1e-3 elementwise gap is a thousandth of a pixel:
# float32 accumulation order, not a different graph. What the app reads is asserted tightly instead.
assert worst < 1e-2, f"raw outputs differ too much: {worst}"
assert worst_score < 1e-5, f"class scores differ: {worst_score}"
assert worst_box < 1e-5, f"boxes differ: {worst_box}"
torch.jit.save(torch.jit.trace(tm, torch.zeros(1, 3, S, S)), "./out/phone_detector.ts")
print("TorchScript traced and saved -> out/phone_detector.ts")
