"""Project paths. Override the root with NFL_PICKEM_ROOT."""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(os.environ.get("NFL_PICKEM_ROOT", Path(__file__).resolve().parents[2]))
DATA = ROOT / "data"
RAW = DATA / "raw"
PROCESSED = DATA / "processed"
MANUAL = DATA / "manual"
ARTIFACTS = ROOT / "artifacts"
MANIFESTS = ARTIFACTS / "manifests"
RUNS = ARTIFACTS / "runs"
MODELS = ARTIFACTS / "models"
REPORTS = ARTIFACTS / "reports"
CONFIGS = ROOT / "configs"


def ensure_dirs() -> None:
    for p in (RAW, PROCESSED, MANUAL, MANIFESTS, RUNS, MODELS, REPORTS):
        p.mkdir(parents=True, exist_ok=True)
