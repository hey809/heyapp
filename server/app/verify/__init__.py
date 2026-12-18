"""v6.0 face + ID verification, run on this server with models we host (VERIFICATION.md, models/LICENSES.md).

face.py      detection, landmarks, quality, embeddings (OpenCV YuNet + SFace), passive anti-spoof (MiniFASNet)
liveness.py  the active challenge, decided from per-frame observations
ocr.py       card crop + RapidOCR;   mrz.py  ICAO 9303;   aadhaar.py  Secure QR;   national_id.py  generic cards
names.py     name matching;          pipeline.py  orchestration;   store.py  encryption, retention
decide.py    the 7.2 decision engine;   recover.py  the 7.3 identity-recovery token

Heavy imports (cv2, onnxruntime, rapidocr) happen lazily, inside functions, so the rest of the server starts fast and
the old tests don't pay for them."""
