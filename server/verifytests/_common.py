"""Shared set-up for the evaluation scripts: makes `app` importable without a real .env."""

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
_tmp = tempfile.mkdtemp(prefix="hey-verifytests-")
os.environ.setdefault("DATABASE_URL", f"sqlite+aiosqlite:///{_tmp}/eval.db")
os.environ.setdefault("DATA_DIR", f"{_tmp}/data")
os.environ.setdefault("SECRET_KEY", "evaluation-only-not-a-real-secret-0123456789")
os.environ.setdefault("VERIFY_KEY", "ZXZhbHVhdGlvbi1vbmx5LW5vdC1hLXJlYWwta2V5ISE=")  # "evaluation-only-not-a-real-key!!"
RESULTS = ROOT / "verifytests" / "results"
RESULTS.mkdir(exist_ok=True)
