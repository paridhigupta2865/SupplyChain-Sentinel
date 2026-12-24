"""Supplier, dependency edge, and ML risk prediction ORM models."""

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.session import Base


class Supplier(Base):
    __tablename__ = "suppliers"
    __table_args__ = (
        Index("ix_suppliers_region_tier", "region", "tier"),
        Index("ix_suppliers_active_category", "is_active", "category"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    code: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(160), index=True, nullable=False)
    category: Mapped[str] = mapped_column(String(80), index=True, nullable=False)
    country: Mapped[str] = mapped_column(String(80), nullable=False)
    region: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    tier: Mapped[int] = mapped_column(Integer, default=1, nullable=False)  # 1=direct, 2/3=sub-tier
    contact_email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)

    # Operational risk features (used directly by ML inference)
    lead_time_days: Mapped[float] = mapped_column(Float, nullable=False, default=14.0)
    avg_delivery_delay_days: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    on_time_delivery_rate: Mapped[float] = mapped_column(Float, nullable=False, default=0.92)
    historical_disruptions: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    financial_stability_score: Mapped[float] = mapped_column(Float, nullable=False, default=75.0)
    dependency_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.35)
    backup_supplier_available: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    single_source: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    annual_spend_usd: Mapped[float] = mapped_column(Float, nullable=False, default=250000.0)

    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    predictions: Mapped[list["RiskPrediction"]] = relationship(
        "RiskPrediction", back_populates="supplier", cascade="all, delete-orphan"
    )
    inventory_items: Mapped[list["InventoryItem"]] = relationship(  # type: ignore[name-defined]
        "InventoryItem", back_populates="supplier"
    )


class SupplierDependency(Base):
    """
    Directed edge representing how an upstream supplier feeds either another
    supplier (`downstream_supplier_id`) or an internal production unit (`dependent_unit`).
    """

    __tablename__ = "supplier_dependencies"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    upstream_supplier_id: Mapped[int] = mapped_column(
        ForeignKey("suppliers.id", ondelete="CASCADE"), index=True, nullable=False
    )
    downstream_supplier_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("suppliers.id", ondelete="SET NULL"), index=True, nullable=True
    )
    dependent_unit: Mapped[str] = mapped_column(String(120), nullable=False)
    criticality: Mapped[str] = mapped_column(String(24), default="medium", nullable=False)
    dependency_weight: Mapped[float] = mapped_column(Float, default=0.5, nullable=False)
    revenue_at_risk_usd: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class RiskPrediction(Base):
    """
    Stores persisted ML inference outputs (distinct from verified disruption facts).
    """

    __tablename__ = "risk_predictions"
    __table_args__ = (
        Index("ix_risk_predictions_supplier_date", "supplier_id", "predicted_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    supplier_id: Mapped[int] = mapped_column(
        ForeignKey("suppliers.id", ondelete="CASCADE"), index=True, nullable=False
    )
    model_version: Mapped[str] = mapped_column(String(64), nullable=False)
    risk_probability: Mapped[float] = mapped_column(Float, nullable=False)
    risk_category: Mapped[str] = mapped_column(String(24), index=True, nullable=False)
    base_value: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    top_factors: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    is_model_prediction: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    predicted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        index=True,
        nullable=False,
    )

    supplier: Mapped["Supplier"] = relationship("Supplier", back_populates="predictions")
