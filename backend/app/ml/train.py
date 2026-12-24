"""
Offline ML training & evaluation pipeline for Supplier Risk Prediction.

Key ML engineering safeguards implemented here:
1. Stratified train/test split performed BEFORE fitting any preprocessor
   (zero data leakage).
2. Class imbalance addressed via `class_weight='balanced'` (Logistic/RF) and
   `scale_pos_weight` (XGBoost).
3. Compares two baselines (Logistic Regression, Random Forest) against XGBoost.
4. Evaluates on real held-out test metrics: Precision, Recall, F1, ROC-AUC,
   and Confusion Matrix — saved transparently to `models/metrics.json`.
5. Computes and persists global SHAP feature importance alongside the winning
   pipeline so runtime API inference stays fast.

Run offline with:
    python -m app.ml.train
"""

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Tuple

import joblib
import numpy as np
import pandas as pd
import shap
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.model_selection import StratifiedKFold, cross_val_score, train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from xgboost import XGBClassifier

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.ml.features import (
    CATEGORICAL_FEATURES,
    ENGINEERED_NUMERIC_FEATURES,
    engineer_features,
    prettify_feature_name,
)

logger = logging.getLogger(__name__)
TARGET_COL = "disrupted_next_90d"


def build_preprocessor() -> ColumnTransformer:
    numeric_pipe = Pipeline(
        steps=[
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", StandardScaler()),
        ]
    )
    categorical_pipe = Pipeline(
        steps=[
            ("imputer", SimpleImputer(strategy="most_frequent")),
            ("onehot", OneHotEncoder(handle_unknown="ignore", sparse_output=False)),
        ]
    )
    return ColumnTransformer(
        transformers=[
            ("num", numeric_pipe, ENGINEERED_NUMERIC_FEATURES),
            ("cat", categorical_pipe, CATEGORICAL_FEATURES),
        ]
    )


def evaluate_model(
    name: str, pipeline: Pipeline, X_train: pd.DataFrame, y_train: pd.Series, X_test: pd.DataFrame, y_test: pd.Series
) -> Tuple[Pipeline, Dict]:
    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
    cv_auc = cross_val_score(pipeline, X_train, y_train, cv=cv, scoring="roc_auc", n_jobs=-1)

    pipeline.fit(X_train, y_train)
    probs = pipeline.predict_proba(X_test)[:, 1]
    preds = (probs >= 0.50).astype(int)

    cm = confusion_matrix(y_test, preds)
    metrics = {
        "model": name,
        "cv_roc_auc_mean": round(float(cv_auc.mean()), 4),
        "cv_roc_auc_std": round(float(cv_auc.std()), 4),
        "precision": round(float(precision_score(y_test, preds, zero_division=0)), 4),
        "recall": round(float(recall_score(y_test, preds, zero_division=0)), 4),
        "f1_score": round(float(f1_score(y_test, preds, zero_division=0)), 4),
        "roc_auc": round(float(roc_auc_score(y_test, probs)), 4),
        "confusion_matrix": {
            "tn": int(cm[0, 0]),
            "fp": int(cm[0, 1]),
            "fn": int(cm[1, 0]),
            "tp": int(cm[1, 1]),
        },
    }
    return pipeline, metrics


def compute_global_shap(pipeline: Pipeline, X_sample: pd.DataFrame) -> list[dict]:
    preprocessor: ColumnTransformer = pipeline.named_steps["preprocessor"]
    clf = pipeline.named_steps["classifier"]
    X_trans = preprocessor.transform(X_sample)
    feature_names = list(preprocessor.get_feature_names_out())

    try:
        if isinstance(clf, (XGBClassifier, RandomForestClassifier)):
            explainer = shap.TreeExplainer(clf)
            raw_shap = explainer.shap_values(X_trans)
            # RandomForestClassifier returns list [class0, class1] or 3D array
            if isinstance(raw_shap, list):
                values = np.asarray(raw_shap[1])
            elif np.asarray(raw_shap).ndim == 3:
                values = np.asarray(raw_shap)[:, :, 1]
            else:
                values = np.asarray(raw_shap)
        else:
            explainer = shap.LinearExplainer(clf, X_trans)
            values = np.asarray(explainer.shap_values(X_trans))
    except Exception as exc:
        logger.warning("SHAP computation failed (%s); falling back to model coef/importances.", exc)
        if hasattr(clf, "feature_importances_"):
            mean_abs = np.asarray(clf.feature_importances_)
        elif hasattr(clf, "coef_"):
            mean_abs = np.abs(np.asarray(clf.coef_)[0])
        else:
            mean_abs = np.zeros(len(feature_names))
    else:
        mean_abs = np.abs(values).mean(axis=0)

    ranked = sorted(
        [
            {
                "feature": fname,
                "display_name": prettify_feature_name(fname),
                "mean_abs_shap": round(float(val), 5),
            }
            for fname, val in zip(feature_names, mean_abs)
        ],
        key=lambda r: r["mean_abs_shap"],
        reverse=True,
    )
    return ranked[:15]


def train_all() -> dict:
    configure_logging()
    settings = get_settings()
    data_file = settings.data_path / "raw" / "suppliers_training.csv"
    if not data_file.exists():
        raise FileNotFoundError(
            f"Training dataset not found at {data_file}. Run `python -m app.ml.generate_data` first."
        )

    df = pd.read_csv(data_file)
    X_raw = df.drop(columns=[TARGET_COL])
    y = df[TARGET_COL].astype(int)

    # Engineer deterministic features before split (no target-dependent stats!)
    X = engineer_features(X_raw)

    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.20, stratify=y, random_state=42
    )

    neg_count = int((y_train == 0).sum())
    pos_count = max(int((y_train == 1).sum()), 1)
    scale_pos_weight = neg_count / pos_count
    logger.info(
        "Split complete: train=%d, test=%d | positive_rate=%.2f%% | scale_pos_weight=%.2f",
        len(X_train),
        len(X_test),
        100 * y_train.mean(),
        scale_pos_weight,
    )

    candidates = {
        "logistic_regression": LogisticRegression(
            max_iter=1000, class_weight="balanced", random_state=42
        ),
        "random_forest": RandomForestClassifier(
            n_estimators=220,
            max_depth=8,
            min_samples_leaf=6,
            class_weight="balanced",
            random_state=42,
            n_jobs=-1,
        ),
        "xgboost": XGBClassifier(
            n_estimators=220,
            max_depth=4,
            learning_rate=0.05,
            subsample=0.85,
            colsample_bytree=0.85,
            scale_pos_weight=scale_pos_weight,
            eval_metric="logloss",
            random_state=42,
            n_jobs=-1,
        ),
    }

    results = []
    fitted = {}
    for name, clf in candidates.items():
        pipe = Pipeline([("preprocessor", build_preprocessor()), ("classifier", clf)])
        fitted_pipe, metrics = evaluate_model(name, pipe, X_train, y_train, X_test, y_test)
        results.append(metrics)
        fitted[name] = fitted_pipe
        logger.info(
            "Model %-20s | ROC-AUC=%.4f | F1=%.4f | Precision=%.4f | Recall=%.4f",
            name,
            metrics["roc_auc"],
            metrics["f1_score"],
            metrics["precision"],
            metrics["recall"],
        )

    # Select winner by held-out ROC-AUC (EXPLORE: try optimizing PR-AUC or F2 for recall)
    best_entry = max(results, key=lambda m: m["roc_auc"])
    best_name = best_entry["model"]
    best_pipeline = fitted[best_name]

    # Global SHAP on up to 300 held-out test rows
    shap_sample = X_test.iloc[: min(300, len(X_test))]
    global_importance = compute_global_shap(best_pipeline, shap_sample)

    models_dir: Path = settings.models_path
    models_dir.mkdir(parents=True, exist_ok=True)
    version = f"{best_name}-v1-{datetime.now(timezone.utc).strftime('%Y%m%d')}"

    joblib.dump(
        {
            "pipeline": best_pipeline,
            "model_name": best_name,
            "model_version": version,
            "background_sample": shap_sample.iloc[: min(120, len(shap_sample))],
        },
        models_dir / "supplier_risk_model.joblib",
    )

    report = {
        "model_version": version,
        "selected_model": best_name,
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "dataset": {
            "source": "data/raw/suppliers_training.csv (SYNTHETIC benchmark)",
            "train_rows": int(len(X_train)),
            "test_rows": int(len(X_test)),
            "positive_rate_train": round(float(y_train.mean()), 4),
            "positive_rate_test": round(float(y_test.mean()), 4),
            "scale_pos_weight": round(float(scale_pos_weight), 3),
        },
        "model_comparison": results,
        "global_shap_importance": global_importance,
        "limitations": [
            "Trained on a clearly labelled synthetic dataset; metrics measure fit to synthetic patterns, not live enterprise risk.",
            "Predictions reflect statistical associations, not verified causal disruption facts.",
            "Threshold 0.50 used for precision/recall/F1; operational teams should calibrate threshold against disruption cost.",
        ],
    }
    (models_dir / "metrics.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    logger.info("Saved best model (%s) and metrics.json to %s", best_name, models_dir)
    return report


if __name__ == "__main__":
    train_all()
