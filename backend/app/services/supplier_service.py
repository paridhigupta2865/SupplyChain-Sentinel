"""Supplier business logic: CRUD, pagination, filtering, ML scoring, and SHAP persistence."""

from typing import Optional, Tuple

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.core.cache import app_cache
from app.ml.explainer import shap_explainer_service
from app.ml.inference import risk_model_service
from app.models.supplier import RiskPrediction, Supplier


def _supplier_to_dict(s: Supplier) -> dict:
    return {
        "lead_time_days": s.lead_time_days,
        "avg_delivery_delay_days": s.avg_delivery_delay_days,
        "on_time_delivery_rate": s.on_time_delivery_rate,
        "historical_disruptions": s.historical_disruptions,
        "financial_stability_score": s.financial_stability_score,
        "dependency_score": s.dependency_score,
        "annual_spend_usd": s.annual_spend_usd,
        "tier": s.tier,
        "backup_supplier_available": s.backup_supplier_available,
        "single_source": s.single_source,
        "region": s.region,
        "category": s.category,
    }


def get_latest_predictions_map(db: Session) -> dict[int, RiskPrediction]:
    """Fetch the latest prediction row per supplier in a single SQL query."""
    subq = (
        db.query(
            RiskPrediction.supplier_id,
            func.max(RiskPrediction.predicted_at).label("max_ts"),
        )
        .group_by(RiskPrediction.supplier_id)
        .subquery()
    )
    rows = (
        db.query(RiskPrediction)
        .join(
            subq,
            (RiskPrediction.supplier_id == subq.c.supplier_id)
            & (RiskPrediction.predicted_at == subq.c.max_ts),
        )
        .all()
    )
    return {r.supplier_id: r for r in rows}


def serialize_supplier(s: Supplier, latest_pred: Optional[RiskPrediction]) -> dict:
    return {
        "id": s.id,
        "code": s.code,
        "name": s.name,
        "category": s.category,
        "country": s.country,
        "region": s.region,
        "tier": s.tier,
        "contact_email": s.contact_email,
        "lead_time_days": s.lead_time_days,
        "avg_delivery_delay_days": s.avg_delivery_delay_days,
        "on_time_delivery_rate": s.on_time_delivery_rate,
        "historical_disruptions": s.historical_disruptions,
        "financial_stability_score": s.financial_stability_score,
        "dependency_score": s.dependency_score,
        "backup_supplier_available": s.backup_supplier_available,
        "single_source": s.single_source,
        "annual_spend_usd": s.annual_spend_usd,
        "is_active": s.is_active,
        "created_at": s.created_at,
        "updated_at": s.updated_at,
        "latest_risk_probability": latest_pred.risk_probability if latest_pred else None,
        "latest_risk_category": latest_pred.risk_category if latest_pred else None,
    }


def list_suppliers(
    db: Session,
    page: int = 1,
    page_size: int = 12,
    search: Optional[str] = None,
    region: Optional[str] = None,
    risk_category: Optional[str] = None,
) -> Tuple[list[dict], int]:
    query = db.query(Supplier).filter(Supplier.is_active.is_(True))
    if search:
        term = f"%{search.strip()}%"
        query = query.filter(
            or_(
                Supplier.name.ilike(term),
                Supplier.code.ilike(term),
                Supplier.category.ilike(term),
                Supplier.country.ilike(term),
            )
        )
    if region:
        query = query.filter(Supplier.region == region)

    pred_map = get_latest_predictions_map(db)
    all_suppliers = query.order_by(Supplier.name.asc()).all()

    items = [serialize_supplier(s, pred_map.get(s.id)) for s in all_suppliers]
    if risk_category:
        items = [i for i in items if i["latest_risk_category"] == risk_category]

    total = len(items)
    start = (page - 1) * page_size
    return items[start : start + page_size], total


def predict_and_persist(db: Session, supplier: Supplier, include_shap: bool = True) -> RiskPrediction:
    s_dict = _supplier_to_dict(supplier)
    result = risk_model_service.predict_supplier(s_dict)

    base_value = None
    top_factors = []
    if include_shap:
        base_value, top_factors = shap_explainer_service.explain_supplier(s_dict, top_n=8)

    pred = RiskPrediction(
        supplier_id=supplier.id,
        model_version=result["model_version"],
        risk_probability=result["risk_probability"],
        risk_category=result["risk_category"],
        base_value=base_value,
        top_factors=top_factors,
        is_model_prediction=True,
    )
    db.add(pred)
    db.commit()
    db.refresh(pred)
    app_cache.invalidate("dashboard:")
    app_cache.invalidate("deps:")
    return pred


def batch_score_suppliers(db: Session) -> int:
    suppliers = db.query(Supplier).filter(Supplier.is_active.is_(True)).all()
    for s in suppliers:
        predict_and_persist(db, s, include_shap=True)
    return len(suppliers)
