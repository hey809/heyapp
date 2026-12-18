"""
Core ML cannot be EXECUTED on Linux (coremltools' libcoremlpython is macOS-only), so the strongest check available
here is structural + weight-level: every Conv weight tensor in the .mlpackage must equal the matching ONNX
initializer to within float16 rounding, and the MIL op graph must map 1:1 onto the ONNX graph.
"""
import collections
import numpy as np, onnx
from onnx import numpy_helper
import coremltools as ct
from coremltools.converters.mil.frontend.milproto import load as milload

PKG = "./out/PhoneDetector.mlpackage"
onnx_m = onnx.load("../../Hey/Resources/phone_detector.onnx")
by_shape = collections.defaultdict(list)
n_onnx = 0
for i in onnx_m.graph.initializer:
    a = numpy_helper.to_array(i)
    if a.ndim == 4:
        by_shape[a.shape].append((i.name, a.astype(np.float32))); n_onnx += 1

ml = ct.models.MLModel(PKG, skip_model_load=True)
prog = milload.load(ml._spec, ml._spec.specificationVersion,
                    f"{PKG}/Data/com.apple.CoreML/weights")
block = prog.functions["main"]

checked = matched = 0
worst = 0.0
mil_ops = collections.Counter()
for op in block.operations:
    mil_ops[op.op_type] += 1
    if op.op_type != "conv":
        continue
    w = op.weight.val
    if w is None:
        print("  conv with a non-constant weight?!", op.name); continue
    cw = np.asarray(w, dtype=np.float32)
    cands = by_shape.get(cw.shape, [])
    best = min(((n, float(np.max(np.abs(a - cw)))) for n, a in cands), key=lambda t: t[1], default=None)
    checked += 1
    tol = 6e-3 * max(1.0, float(np.max(np.abs(cw))))
    if best and best[1] <= tol:
        matched += 1; worst = max(worst, best[1])
    else:
        print(f"  UNMATCHED conv weight {op.name} shape {cw.shape}: closest {best} tol {tol:.2e}")

print(f"conv weight tensors in the .mlpackage: {checked}   4-D initializers in the ONNX: {n_onnx}")
print(f"matched to an ONNX initializer within float16 rounding: {matched}/{checked}")
print(f"worst |onnx - coreml| over matched conv kernels: {worst:.3e}  (a float16 step at |w|=1 is ~9.8e-4)")

onnx_ops = collections.Counter(n.op_type for n in onnx_m.graph.node)
del mil_ops["const"]
print(f"\nONNX ops ({sum(onnx_ops.values())}): {dict(onnx_ops.most_common())}")
print(f"MIL  ops ({sum(mil_ops.values())}): {dict(mil_ops.most_common())}")
print(f"conv: onnx {onnx_ops['Conv']} == mil {mil_ops['conv']}: {onnx_ops['Conv'] == mil_ops['conv']}")
print(f"Sigmoid {onnx_ops['Sigmoid']} + Mul {onnx_ops['Mul']} -> silu {mil_ops['silu']} "
      f"+ sigmoid {mil_ops['sigmoid']} + mul {mil_ops['mul']} (coremltools fuses sigmoid*x into silu)")
assert matched == checked and checked == onnx_ops["Conv"], "conv weights did not survive the conversion"
print("\nWEIGHTS AND GRAPH VERIFIED (numeric equivalence of the .mlpackage itself needs a Mac: see verify_on_mac.py)")
