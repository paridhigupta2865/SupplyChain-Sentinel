# ML Methodology
- Dataset: Clearly labelled synthetic benchmark (`app/ml/generate_data.py`, seed=42, 2,400 rows, ~24-30% positive rate).
- Split: Stratified 80/20 before fitting preprocessors (prevents data leakage).
- Models compared: Logistic Regression (balanced), Random Forest (balanced), XGBoost (`scale_pos_weight`).
- Metrics persisted to `models/metrics.json`: CV ROC-AUC, held-out Precision, Recall, F1, ROC-AUC, Confusion Matrix.
- Explainability: SHAP `TreeExplainer` (or `LinearExplainer`) for global & per-supplier local attribution.
