"""
TorchScript -> Core ML .mlpackage for VNCoreMLRequest.

Interface chosen to match what the ONNX path did, so the Swift box maths is unchanged:
  input  "image"  : 320x320 BGRA/RGB CVPixelBuffer, scaled by 1/255, colour layout RGB  (Vision feeds the camera
                    frame straight in; VNImageCropAndScaleOption.scaleFill reproduces the ONNX path's STRETCH)
  output "output0": MultiArray [1, 6, 2100] — rows 0..3 cx,cy,w,h in 0...320, row 4 phone, row 5 face
"""
import coremltools as ct
import numpy as np, torch

S = 320
ts = torch.jit.load("./out/phone_detector.ts").eval()

mlmodel = ct.convert(
    ts,
    inputs=[ct.ImageType(name="image", shape=(1, 3, S, S), scale=1 / 255.0, bias=[0, 0, 0],
                         color_layout=ct.colorlayout.RGB, channel_first=True)],
    outputs=[ct.TensorType(name="output0", dtype=np.float32)],
    convert_to="mlprogram",
    minimum_deployment_target=ct.target.iOS16,
)

m = mlmodel._spec.description
mlmodel.short_description = ("Hey view-once room check: YOLOv8n, 320x320, classes 0=phone 1=face. "
                             "Converted from Hey/Resources/phone_detector.onnx (Ultralytics 8.3.40).")
mlmodel.author = "Peacehaven / Ultralytics AGPL-3.0"
mlmodel.version = "1.0"
mlmodel.save("./out/PhoneDetector.mlpackage")
print("saved ./out/PhoneDetector.mlpackage")
print("spec inputs :", [(i.name, i.type.WhichOneof("Type")) for i in m.input])
print("spec outputs:", [(o.name, o.type.WhichOneof("Type")) for o in m.output])
for i in m.input:
    if i.type.WhichOneof("Type") == "imageType":
        print(f"  image {i.name}: {i.type.imageType.width}x{i.type.imageType.height} "
              f"colorspace={i.type.imageType.colorSpace}")
