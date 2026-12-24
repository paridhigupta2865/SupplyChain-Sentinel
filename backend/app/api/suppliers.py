"""Supplier CRUD + ML Risk Prediction + Local SHAP Explanation routes."""

import math
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.cache import app_cache
from app.core.security import get_current_user
from app.database.session import get_db
from app.models.disruption import DisruptionEvent
from app.models.supplier import RiskPrediction, Supplier
from app.schemas.common import MessageResponse, PaginatedResponse
from app.schemas.supplier import (
    RiskPredictionOut,
    SupplierCreate,
    SupplierExplanationOut,
    SupplierOut,
    SupplierUpdate,
)
from app.services.supplier_service import (
    batch_score_suppliers,
    get_latest_predictions_map,
    list_suppliers,
    predict_and_persist,
    serialize_supplier,
)

router = APIRouter(prefix="/suppliers", tags=["Suppliers"])


@router.get("", response_model=PaginatedResponse[SupplierOut])
def get_suppliers(
    page: int = Query(1, ge=1),
    page_size: int = Query(12, ge=1, le=100),
    search: Optional[str] = None,
    region: Optional[str] = None,
    risk_category: Optional[str] = None,
    db: Session = Depends(get_db),
    _user=Depends(get_current_user),
):
    items, total = list_suppliers(db, page=page, page_size=page_size, search=search, region=region, risk_category=risk_category)
    return PaginatedResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=max(1, math.ceil(total / page_size)),
    )


@router.post("", response_model=SupplierOut, status_code=status.HTTP_201_CREATED)
def create_supplier(
    payload: SupplierCreate,
    db: Session = Depends(get_db),
    _user=Depends(get_current_user),
):
    if db.query(Supplier).filter(Supplier.code == payload.code).first():
        raise HTTPException(status_code=409, detail=f"Supplier code '{payload.code}' already exists.")
    supplier = Supplier(**payload.model_dump())
    db.add(supplier)
    db.commit()
    db.refresh(supplier)
    app_cache.invalidate("dashboard:")
    app_cache.invalidate("deps:")
    return serialize_supplier(supplier, None)


@router.get("/{supplier_id}", response_model=dict)
def get_supplier_detail(
    supplier_id: int,
    db: Session = Depends(get_db),
    _user=Depends(get_current_user),
):
    supplier = db.query(Supplier).filter(Supplier.id == supplier_id).first()
    if not supplier:
        raise HTTPException(status_code=404, detail="Supplier not found.")
    latest = get_latest_predictions_map(db).get(supplier.id)
    events = (
        db.query(DisruptionEvent)
        .filter(DisruptionEvent.supplier_id == supplier.id)
        .order_by(DisruptionEvent.occurred_at.desc())
        .all()
    )
    return {
        "supplier": serialize_supplier(supplier, latest),
        "latest_prediction": RiskPredictionOut.model_validate(latest).model_dump() if latest else None,
        "disruption_history": [
            {
                "id": e.id,
                "title": e.title,
                "event_type": e.event_type,
                "severity": e.severity,
                "description": e.description,
                "source_name": e.source_name,
                "verified": e.verified,
                "occurred_at": e.occurred_at.isoformat(),
            }
            for e in events
        ],
    }


@router.put("/{supplier_id}", response_model=SupplierOut)
def update_supplier(
    supplier_id: int,
    payload: SupplierUpdate,
    db: Session = Depends(get_db),
    _user=Depends(get_current_user),
):
    supplier = db.query(Supplier).filter(Supplier.id == supplier_id).first()
    if not supplier:
        raise HTTPException(status_code=404, detail="Supplier not found.")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(supplier, field, value)
    db.commit()
    db.refresh(supplier)
    app_cache.invalidate("dashboard:")
    app_cache.invalidate("deps:")
    latest = get_latest_predictions_map(db).get(supplier.id)
    return serialize_supplier(supplier, latest)


@router.delete("/{supplier_id}", response_model=MessageResponse)
def delete_supplier(
    supplier_id: int,
    db: Session = Depends(get_db),
    _user=Depends(get_current_user),
):
    supplier = db.query(Supplier).filter(Supplier.id == supplier_id).first()
    if not supplier:
        raise HTTPException(status_code=404, detail="Supplier not found.")
    supplier.is_active = False  # Soft delete preserves historical audit trail
    db.commit()
    app_cache.invalidate("dashboard:")
    app_cache.invalidate("deps:")
    return MessageResponse(message=f"Supplier '{supplier.code}' deactivated.")


@router.post("/{supplier_id}/predict", response_model=RiskPredictionOut)
def predict_supplier_risk(
    supplier_id: int,
    db: Session = Depends(get_db),
    _user=Depends(get_current_user),
):
    supplier = db.query(Supplier).filter(Supplier.id == supplier_id).first()
    if not supplier:
        raise HTTPException(status_code=404, detail="Supplier not found.")
    try:
        pred = predict_and_persist(db, supplier, include_shap=True)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return RiskPredictionOut.model_validate(pred)


@router.get("/{supplier_id}/explain", response_model=SupplierExplanationOut)
def explain_supplier_risk(
    supplier_id: int,
    refresh: bool = False,
    db: Session = Depends(get_db),
    _user=Depends(get_current_user),
):
    supplier = db.query(Supplier).filter(Supplier.id == supplier_id).first()
    if not supplier:
        raise HTTPException(status_code=404, detail="Supplier not found.")
    pred = None
    if not refresh:
        pred = (
            db.query(RiskPrediction)
            .filter(RiskPrediction.supplier_id == supplier_id)
            .order_by(RiskPrediction.predicted_at.desc())
            .first()
        )
    if pred is None or not pred.top_factors:
        try:
            pred = predict_and_persist(db, supplier, include_shap=True)
        except RuntimeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    return SupplierExplanationOut(
        supplier_id=supplier.id,
        supplier_name=supplier.name,
        model_version=pred.model_version,
        risk_probability=pred.risk_probability,
        risk_category=pred.risk_category,
        base_value=pred.base_value or 0.0,
        contributions=pred.top_factors,
        predicted_at=pred.predicted_at,
    )


@router.post("/batch-score", response_model=MessageResponse)
def batch_score(db: Session = Depends(get_db), _user=Depends(get_current_user)):
    try:
        count = batch_score_suppliers(db)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return MessageResponse(message=f"Scored {count} active suppliers with SHAP explanations.")
