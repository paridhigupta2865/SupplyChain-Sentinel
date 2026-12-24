"""
Local SHAP explainer service producing real feature-level attribution
for individual supplier risk predictions.

Design choice:
- Builds the SHAP explainer lazily once per loaded model version so every
  subsequent `/suppliers/{id}/explain` request runs in a few milliseconds.
- Returns contributions sorted by absolute impact (`|shap_value|`), clearly
  labelled `increases_risk` vs `reduces_risk`.
"""

import logging
import threading
from typing import List, Tuple

import numpy as np
import shap
from sklearn.ensemble import RandomForestClassifier
from xgboost import XGBClassifier

from app.ml.features import prettify_feature_name, supplier_dict_to_dataframe
from app.ml.inference import risk_model_service

logger = logging.getLogger(__name__)


class ShapExplainerService:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._explainer = None
        self._model_version = None
        self._feature_names: List[str] = []

    def _ensure_explainer(self) -> None:
        if not risk_model_service.is_loaded:
            if not risk_model_service.load():
                raise RuntimeError("ML model artifact missing; train the model before calling SHAP.")

        with self._lock:
            if self._explainer is not None and self._model_version == risk_model_service.model_version:
                return

            pipe = risk_model_service.pipeline
            preprocessor = pipe.named_steps["preprocessor"]
            clf = pipe.named_steps["classifier"]
            self._feature_names = list(preprocessor.get_feature_names_out())

            if isinstance(clf, (XGBClassifier, RandomForestClassifier)):
                self._explainer = shap.TreeExplainer(clf)
            else:
                bg = risk_model_service.background_sample
                bg_trans = preprocessor.transform(bg) if bg is not None else np.zeros((1, len(self._feature_names)))
                self._explainer = shap.LinearExplainer(clf, bg_trans)

            self._model_version = risk_model_service.model_version
            logger.info("Initialised SHAP explainer for model %s", self._model_version)

    def explain_supplier(self, supplier_data: dict, top_n: int = 8) -> Tuple[float, List[dict]]:
        self._ensure_explainer()
        pipe = risk_model_service.pipeline
        preprocessor = pipe.named_steps["preprocessor"]

        X_eng = supplier_dict_to_dataframe(supplier_data)
        X_trans = preprocessor.transform(X_eng)

        raw_values = self._explainer.shap_values(X_trans)
        base_raw = self._explainer.expected_value

        # Handle binary tree vs linear vs list output shapes cleanly
        if isinstance(raw_values, list):
            row_shap = np.asarray(raw_values[1])[0]
            base_val = float(np.asarray(base_raw)[1])
        elif np.asarray(raw_values).ndim == 3:
            row_shap = np.asarray(raw_values)[0, :, 1]
            base_val = float(np.asarray(base_raw)[1]) if np.ndim(base_raw) > 0 else float(base_raw)
        else:
            row_shap = np.asarray(raw_values)[0]
            base_val = float(np.asarray(base_raw).flatten()[0])

        # Capture unscaled original values where available for human-readable tooltips
        raw_lookup = X_eng.iloc[0].to_dict()
        contributions = []
        for idx, fname in enumerate(self._feature_names):
            clean = fname.replace("num__", "").replace("cat__", "")
            s_val = float(row_shap[idx])
            orig_val = float(raw_lookup[clean]) if clean in raw_lookup else float(X_trans[0, idx])
            contributions.append(
                {
                    "feature": clean,
                    "display_name": prettify_feature_name(fname),
                    "feature_value": round(orig_val, 3),
                    "shap_value": round(s_val, 4),
                    "direction": "increases_risk" if s_val >= 0 else "reduces_risk",
                }
            )

        contributions.sort(key=lambda c: abs(c["shap_value"]), reverse=True)
        return round(base_val, 4), contributions[:top_n]


shap_explainer_service = ShapExplainerService()
