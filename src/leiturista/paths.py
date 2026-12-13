"""Caminhos canônicos e padrões do subprojeto CV (fonte única de verdade)."""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT / "data"
UFPR_AMR_DIR = DATA_DIR / "ufpr_amr"
FINETUNE_DIR = DATA_DIR / "finetune_ufpramr"
MODELS_DIR = ROOT / "models"
CAMPO_DIR = DATA_DIR / "distribuidora_campo"  # fotos de campo (local, gitignored)
FOTOS_NEOENERGIA_DIR = DATA_DIR / "FotosNeoenergia"  # base real Neoenergia, 4 lotes (local, gitignored)
SCENE_LABELS_CSV = DATA_DIR / "distribuidora_campo_rotulado.csv"  # rótulos fracos do LLM (local)
SCENE_WEIGHTS = MODELS_DIR / "scene_medidor.pt"


def fotos_dir() -> Path:
    """Pasta das fotos para rotulagem/demonstração: `LEITURISTA_FOTOS_DIR` ou, sem ele, a base que existir."""
    env = os.environ.get("LEITURISTA_FOTOS_DIR")
    if env:
        return Path(env)
    return CAMPO_DIR if CAMPO_DIR.exists() else FOTOS_NEOENERGIA_DIR

# MLflow: tracking local em SQLite (o file store caiu em maintenance mode no
# mlflow 3.15 — sqlite é o backend recomendado). Ver `docs/finetune_trocr_ufpramr.md`.
MLFLOW_DB = ROOT / "mlflow.db"
DEFAULT_TRACKING_URI = f"sqlite:///{MLFLOW_DB}"
DEFAULT_EXPERIMENT = "trocr-ufpramr"

# UFPR-AMR: contadores com 5 dígitos (leitura = inteiro até 99999).
NUM_READING_DIGITS = 5
