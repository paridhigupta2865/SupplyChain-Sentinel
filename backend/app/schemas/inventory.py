"""Inventory CRUD, movement, anomaly detection, and demand forecast schemas."""

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field


class InventoryItemBase(BaseModel):
    sku: str = Field(min_length=2, max_length=48)
    name: str = Field(min_length=2, max_length=160)
    category: str = Field(min_length=2, max_length=80)
    supplier_id: int
    warehouse: str = "WH-Central"
    current_stock: int = Field(ge=0)
    reorder_point: int = Field(ge=0)
    safety_stock: int = Field(ge=0)
    max_stock: int = Field(ge=1)
    unit_cost_usd: float = Field(gt=0)
    avg_daily_demand: float = Field(ge=0)
    lead_time_days: float = Field(ge=0)


class InventoryItemCreate(InventoryItemBase):
    pass


class InventoryItemUpdate(BaseModel):
    name: Optional[str] = None
    warehouse: Optional[str] = None
    current_stock: Optional[int] = Field(default=None, ge=0)
    reorder_point: Optional[int] = Field(default=None, ge=0)
    safety_stock: Optional[int] = Field(default=None, ge=0)
    max_stock: Optional[int] = Field(default=None, ge=1)
    unit_cost_usd: Optional[float] = Field(default=None, gt=0)
    avg_daily_demand: Optional[float] = Field(default=None, ge=0)
    lead_time_days: Optional[float] = Field(default=None, ge=0)


class InventoryItemOut(InventoryItemBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    supplier_name: Optional[str] = None
    days_of_cover: Optional[float] = None
    status: str  # "healthy" | "low_stock" | "stockout_risk" | "overstock"
    stock_value_usd: float
    updated_at: datetime


class InventoryMovementCreate(BaseModel):
    item_id: int
    movement_type: str = Field(pattern="^(inbound|outbound|adjustment)$")
    quantity: int = Field(gt=0)
    notes: Optional[str] = None


class InventoryMovementOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    item_id: int
    movement_type: str
    quantity: int
    movement_date: datetime
    notes: Optional[str] = None


class InventoryAnomalyOut(BaseModel):
    item_id: int
    sku: str
    item_name: str
    movement_id: int
    movement_date: str
    movement_type: str
    quantity: int
    baseline_mean: float
    z_score: float
    severity: str


class ForecastPoint(BaseModel):
    period_label: str
    actual: Optional[float] = None
    forecast: Optional[float] = None
    projected_stock: Optional[float] = None


class DemandForecastOut(BaseModel):
    item_id: int
    sku: str
    item_name: str
    method: str
    current_stock: int
    reorder_point: int
    avg_forecast_daily_demand: float
    projected_stockout_day: Optional[int] = None
    points: List[ForecastPoint]
