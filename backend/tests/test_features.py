"""Unit tests for deterministic ML feature engineering (no DB required)."""

import pandas as pd

from app.ml.features import (
    ENGINEERED_NUMERIC_FEATURES,
    engineer_features,
    probability_to_category,
    supplier_dict_to_dataframe,
)


def test_engineer_features_columns_and_guards():
    sample = pd.DataFrame(
        [
            {
                "lead_time_days": 0.0,  # guards division by zero
                "avg_delivery_delay_days": 4.0,
                "on_time_delivery_rate": 0.80,
                "historical_disruptions": 3,
                "financial_stability_score": 55.0,
                "dependency_score": 0.8,
                "annual_spend_usd": 500000.0,
                "tier": 1,
                "backup_supplier_available": False,
                "single_source": True,
                "region": "APAC",
                "category": "Semiconductors",
            }
        ]
    )
    out = engineer_features(sample)
    for col in ENGINEERED_NUMERIC_FEATURES:
        assert col in out.columns
    assert out.loc[0, "delay_to_lead_ratio"] == 4.0
    assert out.loc[0, "financial_fragility"] == 0.45
    assert out.loc[0, "unhedged_dependency"] > 0.8


def test_probability_to_category_thresholds():
    assert probability_to_category(0.10) == "low"
    assert probability_to_category(0.30) == "medium"
    assert probability_to_category(0.60) == "high"
    assert probability_to_category(0.85) == "critical"


def test_supplier_dict_to_dataframe_single_row():
    df = supplier_dict_to_dataframe(
        {
            "lead_time_days": 20,
            "avg_delivery_delay_days": 2,
            "on_time_delivery_rate": 0.91,
            "historical_disruptions": 1,
            "financial_stability_score": 78,
            "dependency_score": 0.4,
            "annual_spend_usd": 300000,
            "tier": 2,
            "backup_supplier_available": True,
            "single_source": False,
            "region": "Europe",
            "category": "Raw Metals",
        }
    )
    assert len(df) == 1
    assert df.loc[0, "delay_to_lead_ratio"] == 0.1
