# Guided EDA & Model Evaluation Notebook Blueprint

Convert each section below into a cell inside a Jupyter notebook (`eda_and_modeling.ipynb`)
so you inspect the dataset and challenge the model assumptions yourself instead of treating
`train.py` as a black box.

## Cell 1 — Load Data & Inspect Manifest
```python
import json, pandas as pd
df = pd.read_csv("../data/raw/suppliers_training.csv")
print(json.loads(open("../data/raw/data_manifest.json").read()))
df.info()
df.describe().T
```

## Cell 2 — Check Class Imbalance
```python
print(df["disrupted_next_90d"].value_counts(normalize=True))
# Ask yourself: Why does accuracy mislead on ~24% positive classes?
```

## Cell 3 — Explore Regional & Delay Risk Patterns
```python
print(df.groupby("region")["disrupted_next_90d"].mean().sort_values(ascending=False))
print(df.groupby("disrupted_next_90d")[["avg_delivery_delay_days", "historical_disruptions", "financial_stability_score"]].median())
```

## Cell 4 — Feature Correlation & Leakage Audit
```python
df.select_dtypes("number").corr()["disrupted_next_90d"].sort_values(ascending=False)
# Audit question: Would any feature be unavailable BEFORE a disruption occurs?
```

## Cell 5 — Inspect Trained Model Metrics & SHAP
```python
metrics = json.loads(open("../models/metrics.json").read())
pd.DataFrame(metrics["model_comparison"])
pd.DataFrame(metrics["global_shap_importance"]).head(10)
```
