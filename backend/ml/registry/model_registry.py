"""Model Registry and artifact manager for ML models."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import joblib

logger = logging.getLogger("MLModelRegistry")


class MLModelRegistry:
    """Manages model loading, caching, versioning, and validation metadata."""

    def __init__(self, models_dir: Path | str | None = None) -> None:
        if models_dir is None:
            self.models_dir = Path(__file__).resolve().parents[3] / "data" / "models"
        else:
            self.models_dir = Path(models_dir)
        self._cache: dict[str, Any] = {}

    def get_model(self, model_name: str = "entry_quality") -> Any | None:
        """Loads a model from cache or disk with graceful None on absence."""
        if model_name in self._cache:
            return self._cache[model_name]

        model_path = self.models_dir / f"{model_name}.joblib"
        if not model_path.exists():
            logger.warning("Modelo no encontrado en: %s", model_path)
            return None

        try:
            model = joblib.load(model_path)
            self._cache[model_name] = model
            logger.info("Modelo ML cargado con éxito: %s", model_name)
            return model
        except Exception as exc:
            logger.error("Error al cargar modelo %s: %s", model_name, exc)
            return None

    def get_metadata(self, model_name: str = "entry_quality") -> dict[str, Any]:
        """Loads model evaluation report/metadata if available."""
        report_path = self.models_dir / f"{model_name}_report.json"
        if not report_path.exists():
            return {}
        try:
            with open(report_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as exc:
            logger.warning("No se pudo leer metadata de %s: %s", model_name, exc)
            return {}

    def clear_cache(self) -> None:
        self._cache.clear()
