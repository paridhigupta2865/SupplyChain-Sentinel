"""
Single source of truth for ML feature engineering & column ordering.

Why keep this in its own module?
- Training (`train.py`) and inference (`inference.py`) MUST apply the exact
  same transformations and column order. Otherwise you get silent skew or
  misaligned SHAP explanations.
- Every engineered feature is computed strictly from information available
  AT PREDICTION TIME to prevent target/data leakage.
"""

from typing import Dict, List

import numpy as np
import pandas as pd

# Raw numeric + boolean columns stored on Supplier rows
RAW_NUMERIC_FEATURES: List[str] = [
    "lead_time_days",
    "avg_delivery_delay_days",
    "on_time_delivery_rate",
    "historical_disruptions",
    "financial_stability_score",
    "dependency_score",
    "annual_spend_usd",
    "tier",
    "backup_supplier_available",
    "single_source",
]

CATEGORICAL_FEATURES: List[str] = ["region", "category"]

# Human-friendly labels shown in SHAP charts & UI tooltips
FEATURE_DISPLAY_NAMES: Dict[str, str] = {
    "lead_time_days": "Lead Time (days)",
    "avg_delivery_delay_days": "Avg Delivery Delay (days)",
    "on_time_delivery_rate": "On-Time Delivery Rate",
    "historical_disruptions": "Historical Disruptions",
    "financial_stability_score": "Financial Stability Score",
    "dependency_score": "Supplier Dependency Score",
    "annual_spend_usd": "Annual Spend (USD)",
    "tier": "Supplier Tier",
    "backup_supplier_available": "Backup Supplier Available",
    "single_source": "Single-Source Flag",
    "delay_to_lead_ratio": "Delay-to-Lead-Time Ratio",
    "financial_fragility": "Financial Fragility Index",
    "unhedged_dependency": "Unhedged Dependency Risk",
    "log_annual_spend": "Log Annual Spend",
    "region": "Geographic Region",
    "category": "Supply Category",
}


def engineer_features(df: pd.DataFrame) -> pd.DataFrame:
    """
    Create domain-driven features from raw supplier attributes.
    Works identically on batch training DataFrames and 1-row inference DataFrames.
    """
    out = df.copy()

    # Cast booleans to numeric 0/1 so tree & linear models handle them cleanly
    for bool_col in ("backup_supplier_available", "single_source"):
        if bool_col in out.columns:
            out[bool_col] = out[bool_col].astype(float)

    # 1. Delay severity relative to expected lead time (guards division by zero)
    out["delay_to_lead_ratio"] = out["avg_delivery_delay_days"] / np.maximum(
        out["lead_time_days"], 1.0
    )

    # 2. Inverted financial health (higher = more fragile)
    out["financial_fragility"] = (100.0 - out["financial_stability_score"]) / 100.0

    # 3. Dependency amplified when no backup supplier exists
    out["unhedged_dependency"] = out["dependency_score"] * (
        1.0 + 0.5 * (1.0 - out["backup_supplier_available"]) + 0.35 * out["single_source"]
    )

    # 4. Log-scaled spend to reduce heavy right-skew for linear models
    out["log_annual_spend"] = np.log1p(np.maximum(out["annual_spend_usd"], 0.0))

    return out


ENGINEERED_NUMERIC_FEATURES: List[str] = RAW_NUMERIC_FEATURES + [
    "delay_to_lead_ratio",
    "financial_fragility",
    "unhedged_dependency",
    "log_annual_spend",
]


def supplier_dict_to_dataframe(supplier_data: dict) -> pd.DataFrame:
    """Convert a single Supplier attribute dict into an engineered 1-row DataFrame."""
    row = {
        "lead_time_days": float(supplier_data["lead_time_days"]),
        "avg_delivery_delay_days": float(supplier_data["avg_delivery_delay_days"]),
        "on_time_delivery_rate": float(supplier_data["on_time_delivery_rate"]),
        "historical_disruptions": int(supplier_data["historical_disruptions"]),
        "financial_stability_score": float(supplier_data["financial_stability_score"]),
        "dependency_score": float(supplier_data["dependency_score"]),
        "annual_spend_usd": float(supplier_data["annual_spend_usd"]),
        "tier": int(supplier_data["tier"]),
        "backup_supplier_available": bool(supplier_data["backup_supplier_available"]),
        "single_source": bool(supplier_data["single_source"]),
        "region": str(supplier_data["region"]),
        "category": str(supplier_data["category"]),
    }
    return engineer_features(pd.DataFrame([row]))


def probability_to_category(prob: float) -> str:
    """
    Map calibrated disruption probability to an operational risk tier.
    EXPLORE / EXTEND: Align thresholds with your business cost matrix
    (false negative cost vs false positive cost).
    """
    if prob >= 0.75:
        return "critical"
    if prob >= 0.50:
        return "high"
    if prob >= 0.25:
        return "medium"
    return "low"


def prettify_feature_name(raw_name: str) -> str:
    """Turn ColumnTransformer names like `num__delay_to_lead_ratio` into clean labels."""
    clean = raw_name.replace("num__", "").replace("cat__", "")
    if clean in FEATURE_DISPLAY_NAMES:
        return FEATURE_DISPLAY_NAMES[clean]
    if "_" in clean:
        for cat in CATEGORICAL_FEATURES:
            prefix = f"{cat}_"
            if clean.startswith(prefix):
                return f"{FEATURE_DISPLAY_NAMES.get(cat, cat.title())}: {clean[len(prefix):]}"
    return clean.replace("_", " ").title()
