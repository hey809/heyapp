"""One-off: converts the MiniFASNet anti-spoofing weights (minivision-ai/Silent-Face-Anti-Spoofing, Apache-2.0) from
PyTorch .pth to ONNX. NOT needed to run the server: the converted files ship in models/. Kept for provenance.

    python tools/convert_minifasnet.py <dir with src/model_lib/MiniFASNet.py and the two .pth files> <out dir>

Needs torch + onnx (any recent CPU build). Input of both networks: 1x3x80x80, BGR, float32 0..255 (the upstream
ToTensor does NOT divide by 255). Output: 3 logits; softmax index 1 = "real"."""

import sys
from collections import OrderedDict
from pathlib import Path

import torch

src, out = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
sys.path.insert(0, str(src))
from src.model_lib.MiniFASNet import MiniFASNetV1SE, MiniFASNetV2  # noqa: E402

for name, cls in (("2.7_80x80_MiniFASNetV2", MiniFASNetV2), ("4_0_0_80x80_MiniFASNetV1SE", MiniFASNetV1SE)):
    model = cls(conv6_kernel=(5, 5))
    state = torch.load(src / f"{name}.pth", map_location="cpu", weights_only=True)
    state = OrderedDict((k[7:] if k.startswith("module.") else k, v) for k, v in state.items())
    model.load_state_dict(state)
    model.eval()
    dummy = torch.rand(1, 3, 80, 80) * 255
    target = out / {"2.7_80x80_MiniFASNetV2": "minifasnet_v2_2.7_80x80.onnx", "4_0_0_80x80_MiniFASNetV1SE": "minifasnet_v1se_4.0_80x80.onnx"}[name]
    torch.onnx.export(model, dummy, str(target), input_names=["input"], output_names=["logits"], opset_version=13, dynamo=False)
    print("wrote", target, "torch logits", model(dummy).detach().numpy().round(4).tolist())
