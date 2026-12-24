"""Inventory CRUD, stock movements, anomaly detection, and demand forecast routes."""

import math
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.cache import app_cache
from app.core.security import get_current_user
from app.database.session import get_db
from app.models.inventory import InventoryItem, InventoryMovement
from app.models.supplier import Supplier
from app.schemas.common import PaginatedResponse
from app.schemas.inventory import (
    DemandForecastOut,
    InventoryAnomalyOut,
    InventoryItemCreate,
    InventoryItemOut,
    InventoryItemUpdate,
    InventoryMovementCreate,
    InventoryMovementOut,
)
from app.services.inventory_service import (
    detect_movement_anomalies,
    forecast_item_demand,
    list_inventory_items,
    serialize_inventory_item,
)

router = APIRouter(prefix="/inventory", tags=["Inventory Intelligence"])


@router.get("", response_model=PaginatedResponse[InventoryItemOut])
def get_inventory(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status_filter: Optional[str] = Query(None, alias="status"),
    search: Optional[str] = None,
    db: Session = Depends(get_db),
    _user=Depends(get_current_user),
):
    items, total = list_inventory_items(db, page=page, page_size=page_size, status_filter=status_filter, search=search)
    return PaginatedResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=max(1, math.ceil(total / page_size)),
    )


@router.post("", response_model=InventoryItemOut, status_code=status.HTTP_201_CREATED)
def create_inventory_item(
    payload: InventoryItemCreate,
    db: Session = Depends(get_db),
    _user=Depends(get_current_user),
):
    if db.query(InventoryItem).filter(InventoryItem.sku == payload.sku).first():
        raise HTTPException(status_code=409, detail=f"SKU '{payload.sku}' already exists.")
    if not db.query(Supplier).filter(Supplier.id == payload.supplier_id).first():
        raise HTTPException(status_code=404, detail="Referenced supplier not found.")
    item = InventoryItem(**payload.model_dump())
    db.add(item)
    db.commit()
    db.refresh(item)
    app_cache.invalidate("dashboard:")
    return serialize_inventory_item(item)


@router.put("/{item_id}", response_model=InventoryItemOut)
def update_inventory_item(
    item_id: int,
    payload: InventoryItemUpdate,
    db: Session = Depends(get_db),
    _user=Depends(get_current_user),
):
    item = db.query(InventoryItem).filter(InventoryItem.id == item_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Inventory item not found.")
    for field, val in payload.model_dump(exclude_unset=True).items():
        setattr(item, field, val)
    db.commit()
    db.refresh(item)
    app_cache.invalidate("dashboard:")
    return serialize_inventory_item(item)


@router.post("/movements", response_model=InventoryMovementOut, status_code=status.HTTP_201_CREATED)
def record_movement(
    payload: InventoryMovementCreate,
    db: Session = Depends(get_db),
    _user=Depends(get_current_user),
):
    item = db.query(InventoryItem).filter(InventoryItem.id == payload.item_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Inventory item not found.")

    if payload.movement_type == "inbound":
        item.current_stock += payload.quantity
    elif payload.movement_type == "outbound":
        item.current_stock = max(0, item.current_stock - payload.quantity)
    else:
        item.current_stock = payload.quantity

    mv = InventoryMovement(**payload.model_dump())
    db.add(mv)
    db.commit()
    db.refresh(mv)
    app_cache.invalidate("dashboard:")
    return InventoryMovementOut.model_validate(mv)


@router.get("/anomalies", response_model=List[InventoryAnomalyOut])
def get_inventory_anomalies(
    z_threshold: float = Query(2.4, ge=1.5, le=5.0),
    db: Session = Depends(get_db),
    _user=Depends(get_current_user),
):
    return detect_movement_anomalies(db, z_threshold=z_threshold)


@router.get("/{item_id}/forecast", response_model=DemandForecastOut)
def get_item_forecast(
    item_id: int,
    horizon_days: int = Query(14, ge=7, le=60),
    db: Session = Depends(get_db),
    _user=Depends(get_current_user),
):
    item = db.query(InventoryItem).filter(InventoryItem.id == item_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Inventory item not found.")
    return forecast_item_demand(db, item, horizon_days=horizon_days)
