"""
Inventory intelligence service:
- Stock health classification (`stockout_risk` | `low_stock` | `overstock` | `healthy`).
- Statistical anomaly detection (modified z-score on outbound/inbound movements).
- Demand forecasting using Exponential Smoothing (statsmodels) with graceful
  moving-average fallback for short movement histories.
"""

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import List, Optional

import numpy as np
from sqlalchemy.orm import Session

from app.models.inventory import InventoryItem, InventoryMovement
from app.models.supplier import Supplier


def classify_inventory_status(item: InventoryItem) -> tuple[str, Optional[float]]:
    days_of_cover = (
        round(item.current_stock / item.avg_daily_demand, 1)
        if item.avg_daily_demand > 0
        else None
    )
    if item.current_stock <= item.safety_stock or (
        days_of_cover is not None and days_of_cover < max(3.0, item.lead_time_days * 0.45)
    ):
        return "stockout_risk", days_of_cover
    if item.current_stock <= item.reorder_point:
        return "low_stock", days_of_cover
    if item.current_stock > item.max_stock:
        return "overstock", days_of_cover
    return "healthy", days_of_cover


def serialize_inventory_item(item: InventoryItem, supplier_name: Optional[str] = None) -> dict:
    status, days_of_cover = classify_inventory_status(item)
    return {
        "id": item.id,
        "sku": item.sku,
        "name": item.name,
        "category": item.category,
        "supplier_id": item.supplier_id,
        "supplier_name": supplier_name or (item.supplier.name if item.supplier else None),
        "warehouse": item.warehouse,
        "current_stock": item.current_stock,
        "reorder_point": item.reorder_point,
        "safety_stock": item.safety_stock,
        "max_stock": item.max_stock,
        "unit_cost_usd": item.unit_cost_usd,
        "avg_daily_demand": item.avg_daily_demand,
        "lead_time_days": item.lead_time_days,
        "days_of_cover": days_of_cover,
        "status": status,
        "stock_value_usd": round(item.current_stock * item.unit_cost_usd, 2),
        "updated_at": item.updated_at,
    }


def detect_movement_anomalies(
    db: Session, z_threshold: float = 2.4, limit: int = 25
) -> List[dict]:
    """
    Flag unusual inventory movements whose quantity deviates strongly from that
    item+movement_type historical baseline (z-score > z_threshold).
    """
    movements = (
        db.query(InventoryMovement, InventoryItem)
        .join(InventoryItem, InventoryMovement.item_id == InventoryItem.id)
        .order_by(InventoryMovement.movement_date.desc())
        .all()
    )
    grouped: dict[tuple[int, str], list[tuple[InventoryMovement, InventoryItem]]] = defaultdict(list)
    for mv, item in movements:
        grouped[(item.id, mv.movement_type)].append((mv, item))

    anomalies: list[dict] = []
    for (_item_id, mtype), entries in grouped.items():
        if len(entries) < 6:
            continue
        vals = np.array([e[0].quantity for e in entries], dtype=float)
        mean = float(vals.mean())
        std = float(vals.std(ddof=1))
        if std < 1e-6:
            continue
        for mv, item in entries:
            z = (mv.quantity - mean) / std
            if abs(z) >= z_threshold:
                severity = "critical" if abs(z) >= 3.5 else "high" if abs(z) >= 2.8 else "medium"
                anomalies.append(
                    {
                        "item_id": item.id,
                        "sku": item.sku,
                        "item_name": item.name,
                        "movement_id": mv.id,
                        "movement_date": mv.movement_date.strftime("%Y-%m-%d"),
                        "movement_type": mtype,
                        "quantity": mv.quantity,
                        "baseline_mean": round(mean, 1),
                        "z_score": round(float(z), 2),
                        "severity": severity,
                    }
                )

    anomalies.sort(key=lambda a: abs(a["z_score"]), reverse=True)
    return anomalies[:limit]


def forecast_item_demand(db: Session, item: InventoryItem, horizon_days: int = 14) -> dict:
    """
    Forecast daily outbound demand over the next `horizon_days` using
    Holt-Winters Exponential Smoothing (fallback: 7-day moving average when
    fewer than 14 daily observations exist).
    """
    cutoff = datetime.now(timezone.utc) - timedelta(days=90)
    outbound = (
        db.query(InventoryMovement)
        .filter(
            InventoryMovement.item_id == item.id,
            InventoryMovement.movement_type == "outbound",
            InventoryMovement.movement_date >= cutoff,
        )
        .order_by(InventoryMovement.movement_date.asc())
        .all()
    )

    daily: dict[str, float] = defaultdict(float)
    for mv in outbound:
        key = mv.movement_date.strftime("%Y-%m-%d")
        daily[key] += float(mv.quantity)

    sorted_days = sorted(daily.items())
    series = np.array([v for _, v in sorted_days], dtype=float)

    method = "moving_average_fallback"
    if len(series) >= 14:
        try:
            from statsmodels.tsa.holtwinters import SimpleExpSmoothing

            model = SimpleExpSmoothing(series, initialization_method="estimated").fit(optimized=True)
            forecast_vals = np.maximum(0.0, model.forecast(horizon_days))
            method = "simple_exponential_smoothing"
        except Exception:
            base = float(series[-7:].mean())
            forecast_vals = np.full(horizon_days, max(base, item.avg_daily_demand))
    elif len(series) >= 1:
        base = float(series[-min(7, len(series)) :].mean())
        forecast_vals = np.full(horizon_days, max(base, 0.0))
    else:
        forecast_vals = np.full(horizon_days, max(item.avg_daily_demand, 0.0))

    points: list[dict] = []
    # Include last 14 historical points for visual continuity
    for label, val in sorted_days[-14:]:
        points.append({"period_label": label[5:], "actual": round(val, 1), "forecast": None, "projected_stock": None})

    running_stock = float(item.current_stock)
    projected_stockout_day: Optional[int] = None
    last_date = (
        datetime.strptime(sorted_days[-1][0], "%Y-%m-%d")
        if sorted_days
        else datetime.now(timezone.utc)
    )
    for day_idx, fval in enumerate(forecast_vals, start=1):
        running_stock = max(0.0, running_stock - float(fval))
        if projected_stockout_day is None and running_stock <= 0:
            projected_stockout_day = day_idx
        fdate = last_date + timedelta(days=day_idx)
        points.append(
            {
                "period_label": fdate.strftime("%m-%d"),
                "actual": None,
                "forecast": round(float(fval), 1),
                "projected_stock": round(running_stock, 1),
            }
        )

    return {
        "item_id": item.id,
        "sku": item.sku,
        "item_name": item.name,
        "method": method,
        "current_stock": item.current_stock,
        "reorder_point": item.reorder_point,
        "avg_forecast_daily_demand": round(float(np.mean(forecast_vals)), 2),
        "projected_stockout_day": projected_stockout_day,
        "points": points,
    }


def list_inventory_items(
    db: Session, page: int = 1, page_size: int = 20, status_filter: Optional[str] = None, search: Optional[str] = None
) -> tuple[list[dict], int]:
    query = db.query(InventoryItem).join(Supplier, InventoryItem.supplier_id == Supplier.id)
    if search:
        term = f"%{search.strip()}%"
        query = query.filter((InventoryItem.sku.ilike(term)) | (InventoryItem.name.ilike(term)))

    rows = query.order_by(InventoryItem.sku.asc()).all()
    items = [serialize_inventory_item(r) for r in rows]
    if status_filter:
        items = [i for i in items if i["status"] == status_filter]
    total = len(items)
    start = (page - 1) * page_size
    return items[start : start + page_size], total
