"""
Inference service that loads the saved ML pipeline ONCE (thread-safe singleton).
Never retrains during API requests.
"""

import json
import logging
import threading
from pathlib import Path
from typing import Optional

import joblib

from app.core.config import get_settings
from app.ml.features import probability_to_category, supplier_dict_to_dataframe

logger = logging.getLogger(__name__)


class RiskModelService:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._loaded = False
        self.pipeline = None
        self.model_name: str = "unloaded"
        self.model_version: str = "none"
        self.background_sample = None
        self._metrics_cache: Optional[dict] = None

    def _artifact_path(self) -> Path:
        return get_settings().models_path / "supplier_risk_model.joblib"

    def _metrics_path(self) -> Path:
        return get_settings().models_path / "metrics.json"

    def load(self, force: bool = False) -> bool:
        with self._lock:
            if self._loaded and not force:
                return True
            path = self._artifact_path()
            if not path.exists():
                logger.warning("ML artifact not found at %s. Run `python -m app.ml.train`.", path)
                return False
            bundle = joblib.load(path)
            self.pipeline = bundle["pipeline"]
            self.model_name = bundle["model_name"]
            self.model_version = bundle["model_version"]
            self.background_sample = bundle.get("background_sample")
            self._loaded = True
            logger.info("Loaded ML artifact %s (%s)", self.model_version, self.model_name)
            return True

    @property
    def is_loaded(self) -> bool:
        return self._loaded and self.pipeline is not None

    def get_metrics(self) -> dict:
        if self._metrics_cache is not None:
            return self._metrics_cache
        mpath = self._metrics_path()
        if not mpath.exists():
            return {"status": "not_trained", "message": "Run `python -m app.ml.train` to generate metrics."}
        self._metrics_cache = json.loads(mpath.read_text(encoding="utf-8"))
        return self._metrics_cache

    def predict_supplier(self, supplier_data: dict) -> dict:
        if not self.is_loaded and not self.load():
            raise RuntimeError(
                "Supplier risk model is not trained yet. Run `python -m app.ml.generate_data` "
                "followed by `python -m app.ml.train`."
            )
        X = supplier_dict_to_dataframe(supplier_data)
        prob = float(self.pipeline.predict_proba(X)[0, 1])
        return {
            "model_version": self.model_version,
            "model_name": self.model_name,
            "risk_probability": round(prob, 4),
            "risk_category": probability_to_category(prob),
            "is_model_prediction": True,
        }


risk_model_service = RiskModelService()
