"""
Clearly labelled SYNTHETIC supply-chain dataset generator.

IMPORTANT DISCLAIMER:
- Because real proprietary supplier disruption histories are rarely public,
  this script generates a realistic, reproducible synthetic dataset
  (`data/raw/suppliers_training.csv` and `data/processed/data_manifest.json`)
  with documented correlations, geographic exposure patterns, and realistic
  class imbalance (~24% disrupted / high-risk events).
- It adds Gaussian noise so models achieve realistic, non-trivial ROC-AUC
  rather than fake 1.00 accuracy.
- EXPLORE / EXTEND: Replace `suppliers_training.csv` with a public dataset
  (e.g., DataCo Smart Supply Chain CSV) and map columns in `features.py`.

Run with:
    python -m app.ml.generate_data
"""

import json
import logging
from pathlib import Path

import numpy as np
import pandas as pd

from app.core.config import get_settings
from app.core.logging import configure_logging

logger = logging.getLogger(__name__)

REGIONS = ["APAC", "Europe", "North America", "Latin America", "Middle East & Africa"]
REGION_RISK_PRIOR = {
    "APAC": 0.42,
    "Europe": 0.12,
    "North America": -0.15,
    "Latin America": 0.35,
    "Middle East & Africa": 0.55,
}
CATEGORIES = [
    "Semiconductors",
    "Raw Metals",
    "Packaging",
    "PCB Assemblies",
    "Specialty Chemicals",
    "Logistics",
    "Precision Optics",
    "Power Modules",
]


def generate_training_dataset(n_samples: int = 2400, seed: int = 42) -> pd.DataFrame:
    rng = np.random.default_rng(seed)

    regions = rng.choice(REGIONS, size=n_samples, p=[0.30, 0.24, 0.22, 0.12, 0.12])
    categories = rng.choice(CATEGORIES, size=n_samples)
    tier = rng.choice([1, 2, 3], size=n_samples, p=[0.52, 0.33, 0.15])

    lead_time_days = np.clip(rng.gamma(shape=3.2, scale=6.5, size=n_samples), 3, 95).round(1)
    historical_disruptions = rng.poisson(lam=1.6, size=n_samples).clip(0, 12)
    financial_stability_score = np.clip(rng.normal(loc=70, scale=17, size=n_samples), 15, 99).round(1)
    dependency_score = np.clip(rng.beta(a=2.1, b=3.1, size=n_samples), 0.05, 0.98).round(3)
    backup_supplier_available = rng.random(n_samples) < (0.76 - 0.35 * dependency_score)
    single_source = (~backup_supplier_available) & (rng.random(n_samples) < 0.65)
    annual_spend_usd = np.exp(rng.normal(loc=12.6, scale=1.1, size=n_samples)).round(0)

    # Delivery delay correlates softly with lead time, region, and past disruptions
    region_bias = np.array([REGION_RISK_PRIOR[r] for r in regions])
    avg_delivery_delay_days = np.clip(
        0.08 * lead_time_days
        + 0.75 * historical_disruptions
        + 1.6 * np.maximum(region_bias, 0)
        + rng.normal(0.5, 2.2, size=n_samples),
        0.0,
        35.0,
    ).round(2)

    on_time_delivery_rate = np.clip(
        0.97 - 0.022 * avg_delivery_delay_days - 0.015 * historical_disruptions + rng.normal(0, 0.035, n_samples),
        0.35,
        0.999,
    ).round(3)

    # Latent disruption log-odds (realistic noise so classification is non-trivial)
    cat_bias = np.where(np.isin(categories, ["Semiconductors", "PCB Assemblies", "Power Modules"]), 0.35, 0.0)
    logit = (
        -2.55
        + 0.24 * avg_delivery_delay_days
        + 0.36 * historical_disruptions
        + 0.024 * lead_time_days
        - 0.038 * (financial_stability_score - 65)
        - 3.1 * (on_time_delivery_rate - 0.88)
        + 1.45 * dependency_score
        + 0.55 * (~backup_supplier_available).astype(float)
        + 0.45 * single_source.astype(float)
        + 0.22 * (tier - 1)
        + region_bias
        + cat_bias
        + rng.normal(0, 0.95, size=n_samples)  # irreducible real-world uncertainty
    )
    prob = 1.0 / (1.0 + np.exp(-logit))
    disrupted = (rng.random(n_samples) < prob).astype(int)

    df = pd.DataFrame(
        {
            "lead_time_days": lead_time_days,
            "avg_delivery_delay_days": avg_delivery_delay_days,
            "on_time_delivery_rate": on_time_delivery_rate,
            "historical_disruptions": historical_disruptions,
            "financial_stability_score": financial_stability_score,
            "dependency_score": dependency_score,
            "backup_supplier_available": backup_supplier_available.astype(int),
            "single_source": single_source.astype(int),
            "annual_spend_usd": annual_spend_usd,
            "tier": tier,
            "region": regions,
            "category": categories,
            "disrupted_next_90d": disrupted,
        }
    )
    return df


def main() -> None:
    configure_logging()
    settings = get_settings()
    raw_dir: Path = settings.data_path / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)

    df = generate_training_dataset(n_samples=2400, seed=42)
    out_csv = raw_dir / "suppliers_training.csv"
    df.to_csv(out_csv, index=False)

    manifest = {
        "dataset_type": "SYNTHETIC",
        "rows": int(len(df)),
        "target_column": "disrupted_next_90d",
        "positive_rate": round(float(df["disrupted_next_90d"].mean()), 4),
        "seed": 42,
        "notes": (
            "Synthetic benchmark dataset generated for reproducible ML training "
            "and SHAP integration. Replace with real ERP/procurement disruption logs "
            "before making production sourcing decisions."
        ),
    }
    manifest_path = raw_dir / "data_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    logger.info("Saved %d synthetic rows to %s (positive rate=%.2f%%)", len(df), out_csv, 100 * manifest["positive_rate"])


if __name__ == "__main__":
    main()
