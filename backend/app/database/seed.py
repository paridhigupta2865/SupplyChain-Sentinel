"""
Idempotent PostgreSQL seed script populating SupplyChain Sentinel with:
- Demo admin user (admin@sentinel.local / SentinelAdmin123!)
- 14 realistic synthetic suppliers across 5 regions & 3 tiers
- Dependency edges creating realistic single points of failure (SPOFs)
- 20 inventory SKUs + 45 days of movements (with realistic demand spikes)
- 28 purchase orders
- 12 verified historical disruption events
- Initial ML risk scores + SHAP explanations (if model artifact exists)
- Optional ingestion of `data/sample_docs/*.md` into pgvector

Run manually with:
    python -m app.database.seed
"""

import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.core.security import hash_password
from app.database.session import SessionLocal
from app.ml.inference import risk_model_service
from app.models.disruption import DisruptionEvent, Document
from app.models.inventory import InventoryItem, InventoryMovement, Order
from app.models.supplier import Supplier, SupplierDependency
from app.models.user import User
from app.rag.cleaner import compute_content_hash, extract_text_from_file
from app.rag.pipeline import ingest_document_background
from app.services.supplier_service import batch_score_suppliers

logger = logging.getLogger(__name__)

SUPPLIERS_SEED = [
    ("SUP-001", "Pacific Wafer Corp", "Semiconductors", "Taiwan", "APAC", 1, 48, 8.4, 0.72, 5, 58, 0.89, False, True, 2400000),
    ("SUP-002", "Shenzhen CircuitWorks", "PCB Assemblies", "China", "APAC", 1, 34, 6.2, 0.78, 4, 64, 0.74, False, True, 1650000),
    ("SUP-003", "Nordic Alloy Metals", "Raw Metals", "Sweden", "Europe", 1, 18, 1.4, 0.94, 1, 86, 0.42, True, False, 920000),
    ("SUP-004", "Apex Resin & Chem", "Specialty Chemicals", "Germany", "Europe", 2, 22, 2.3, 0.89, 1, 79, 0.56, True, False, 680000),
    ("SUP-005", "RedSea Freight Lines", "Logistics", "UAE", "Middle East & Africa", 1, 29, 7.1, 0.71, 6, 52, 0.81, False, True, 1180000),
    ("SUP-006", "Midwest Pack Solutions", "Packaging", "USA", "North America", 1, 7, 0.6, 0.97, 0, 91, 0.22, True, False, 340000),
    ("SUP-007", "Kyoto Optics Precision", "Precision Optics", "Japan", "APAC", 2, 31, 3.1, 0.87, 2, 82, 0.68, False, False, 870000),
    ("SUP-008", "Andes Copper Syndicate", "Raw Metals", "Chile", "Latin America", 3, 42, 5.5, 0.79, 3, 61, 0.63, False, False, 740000),
    ("SUP-009", "GreatLakes Power Systems", "Power Modules", "Canada", "North America", 1, 15, 1.2, 0.95, 0, 88, 0.39, True, False, 590000),
    ("SUP-010", "Bengal MicroTech", "PCB Assemblies", "India", "APAC", 2, 27, 4.0, 0.84, 2, 70, 0.51, True, False, 510000),
    ("SUP-011", "Rotterdam ColdChain BV", "Logistics", "Netherlands", "Europe", 1, 12, 1.8, 0.91, 1, 84, 0.45, True, False, 620000),
    ("SUP-012", "Atlas Battery Minerals", "Power Modules", "Morocco", "Middle East & Africa", 3, 39, 6.8, 0.74, 4, 49, 0.77, False, True, 960000),
    ("SUP-013", "Monterrey Precision Cast", "Raw Metals", "Mexico", "Latin America", 2, 16, 2.1, 0.90, 1, 75, 0.36, True, False, 480000),
    ("SUP-014", "Austin Sensor Labs", "Semiconductors", "USA", "North America", 1, 19, 1.1, 0.96, 0, 92, 0.47, True, False, 1120000),
]


def seed_all() -> None:
    configure_logging()
    rng = np.random.default_rng(101)
    db = SessionLocal()
    now = datetime.now(timezone.utc)

    try:
        # 1. Admin demo user
        if not db.query(User).filter(User.email == "admin@sentinel.local").first():
            db.add(
                User(
                    email="admin@sentinel.local",
                    full_name="Sentinel Admin",
                    hashed_password=hash_password("SentinelAdmin123!"),
                    role="admin",
                )
            )
            db.commit()
            logger.info("Created demo user: admin@sentinel.local / SentinelAdmin123!")

        # 2. Suppliers
        if db.query(Supplier).count() == 0:
            for row in SUPPLIERS_SEED:
                (
                    code, name, cat, country, region, tier, lt, delay, otd,
                    hist, fin, dep, backup, single, spend,
                ) = row
                db.add(
                    Supplier(
                        code=code, name=name, category=cat, country=country, region=region,
                        tier=tier, contact_email=f"ops@{code.lower()}.example.com",
                        lead_time_days=lt, avg_delivery_delay_days=delay,
                        on_time_delivery_rate=otd, historical_disruptions=hist,
                        financial_stability_score=fin, dependency_score=dep,
                        backup_supplier_available=backup, single_source=single,
                        annual_spend_usd=spend,
                    )
                )
            db.commit()
            logger.info("Seeded %d suppliers.", len(SUPPLIERS_SEED))

        sup_by_code = {s.code: s for s in db.query(Supplier).all()}

        # 3. Dependencies (create realistic multi-tier links + SPOFs)
        if db.query(SupplierDependency).count() == 0:
            edges = [
                ("SUP-001", None, "Core Compute Assembly Line", "critical", 0.92, 640000),
                ("SUP-001", "SUP-002", "PCB SMT Integration", "high", 0.78, 310000),
                ("SUP-002", None, "Mainboard Production Cell", "critical", 0.85, 490000),
                ("SUP-005", None, "EMEA Distribution Hub", "critical", 0.80, 420000),
                ("SUP-005", "SUP-011", "Port-to-Rail Transfer", "high", 0.65, 210000),
                ("SUP-012", "SUP-009", "Power Pack Sub-Assembly", "critical", 0.83, 380000),
                ("SUP-008", "SUP-003", "Refined Alloy Feedstock", "medium", 0.55, 165000),
                ("SUP-007", None, "Sensor Calibration Unit", "high", 0.70, 275000),
                ("SUP-004", "SUP-002", "Protective Coating Line", "medium", 0.45, 120000),
                ("SUP-014", None, "Edge Sensor Assembly", "medium", 0.50, 215000),
                ("SUP-006", None, "Final Packaging & Dispatch", "low", 0.25, 65000),
                ("SUP-010", None, "Backup Controller Line", "medium", 0.40, 145000),
                ("SUP-009", None, "Grid Power Module Line", "high", 0.62, 290000),
                ("SUP-013", "SUP-009", "Structural Enclosure Feed", "low", 0.30, 90000),
            ]
            for up, down, unit, crit, weight, rev in edges:
                db.add(
                    SupplierDependency(
                        upstream_supplier_id=sup_by_code[up].id,
                        downstream_supplier_id=sup_by_code[down].id if down else None,
                        dependent_unit=unit,
                        criticality=crit,
                        dependency_weight=weight,
                        revenue_at_risk_usd=rev,
                    )
                )
            db.commit()
            logger.info("Seeded %d supplier dependency edges.", len(edges))

        # 4. Inventory items & 40 days of movements
        if db.query(InventoryItem).count() == 0:
            inv_specs = [
                ("SKU-1001", "ARM Logic Wafer 5nm", "Semiconductors", "SUP-001", 85, 180, 110, 600, 420.0, 18.0, 48),
                ("SKU-1002", "RF Transceiver IC", "Semiconductors", "SUP-001", 260, 220, 130, 750, 88.0, 22.0, 48),
                ("SKU-1003", "6-Layer Controller PCB", "PCB Assemblies", "SUP-002", 120, 200, 140, 800, 64.0, 24.0, 34),
                ("SKU-1004", "Industrial Alloy Coil", "Raw Metals", "SUP-003", 540, 220, 100, 900, 52.0, 14.0, 18),
                ("SKU-1005", "Thermal Epoxy Resin", "Specialty Chemicals", "SUP-004", 310, 180, 90, 500, 39.0, 11.0, 22),
                ("SKU-1006", "Corrugated Export Crate", "Packaging", "SUP-006", 1420, 400, 150, 1100, 8.5, 38.0, 7),
                ("SKU-1007", "CMOS Optical Prism", "Precision Optics", "SUP-007", 95, 120, 75, 450, 145.0, 12.0, 31),
                ("SKU-1008", "Copper Busbar Stock", "Raw Metals", "SUP-008", 280, 210, 110, 700, 74.0, 16.0, 42),
                ("SKU-1009", "48V DC Power Module", "Power Modules", "SUP-009", 410, 180, 90, 650, 112.0, 13.0, 15),
                ("SKU-1010", "Lithium Cathode Pack", "Power Modules", "SUP-012", 70, 190, 120, 600, 260.0, 17.0, 39),
                ("SKU-1011", "Aux Sensor PCB", "PCB Assemblies", "SUP-010", 390, 160, 80, 600, 47.0, 12.0, 27),
                ("SKU-1012", "Aluminum Chassis Cast", "Raw Metals", "SUP-013", 620, 200, 100, 520, 33.0, 15.0, 16),
                ("SKU-1013", "MEMS Vibration Sensor", "Semiconductors", "SUP-014", 490, 190, 100, 700, 29.0, 19.0, 19),
                ("SKU-1014", "ESD Anti-Static Sleeve", "Packaging", "SUP-006", 980, 280, 120, 800, 3.2, 26.0, 7),
            ]
            for sku, name, cat, scode, cur, rop, saf, mx, cost, dem, lt in inv_specs:
                item = InventoryItem(
                    sku=sku, name=name, category=cat, supplier_id=sup_by_code[scode].id,
                    warehouse="WH-Central" if lt < 25 else "WH-Coastal",
                    current_stock=cur, reorder_point=rop, safety_stock=saf, max_stock=mx,
                    unit_cost_usd=cost, avg_daily_demand=dem, lead_time_days=lt,
                )
                db.add(item)
                db.flush()

                # 35 days of daily outbound movements + realistic spike anomalies
                for d_back in range(35, 0, -1):
                    qty = max(1, int(rng.normal(dem, max(2.0, dem * 0.16))))
                    # Inject genuine outlier spikes on 3 SKUs so anomaly detection lights up
                    if sku in ("SKU-1001", "SKU-1003", "SKU-1010") and d_back in (3, 9):
                        qty = int(dem * 3.4)
                    db.add(
                        InventoryMovement(
                            item_id=item.id,
                            movement_type="outbound",
                            quantity=qty,
                            movement_date=now - timedelta(days=d_back),
                            notes="Surge consumption" if qty > dem * 2.5 else "Scheduled production draw",
                        )
                    )
            db.commit()
            logger.info("Seeded %d inventory items with 35-day movement histories.", len(inv_specs))

        # 5. Purchase Orders
        if db.query(Order).count() == 0:
            items = db.query(InventoryItem).all()
            statuses = ["pending", "in_transit", "delivered", "delayed"]
            for i in range(1, 29):
                item = items[i % len(items)]
                st = statuses[i % len(statuses)]
                if item.supplier_id in (sup_by_code["SUP-001"].id, sup_by_code["SUP-005"].id, sup_by_code["SUP-012"].id) and i % 2 == 0:
                    st = "delayed"
                qty = int(rng.integers(60, 420))
                ordered = now - timedelta(days=int(rng.integers(10, 65)))
                expected = ordered + timedelta(days=int(item.lead_time_days))
                db.add(
                    Order(
                        order_number=f"PO-2026-{i:04d}",
                        supplier_id=item.supplier_id,
                        item_id=item.id,
                        quantity=qty,
                        order_value_usd=round(qty * item.unit_cost_usd, 2),
                        status=st,
                        ordered_at=ordered,
                        expected_at=expected,
                        delivered_at=expected + timedelta(days=2) if st == "delivered" else None,
                    )
                )
            db.commit()
            logger.info("Seeded 28 purchase orders.")

        # 6. Verified Disruption Events
        if db.query(DisruptionEvent).count() == 0:
            events = [
                ("SUP-001", "APAC", "logistics", "critical", "Kaohsiung export berth backlog", "Severe container vessel queueing added 9 days to outbound wafer shipments.", "Maritime Bulletin", 14),
                ("SUP-001", "APAC", "weather", "high", "Typhoon halt at Taichung logistics park", "48-hour plant power suspension impacted wafer test & packaging.", "Regional Ops Log", 62),
                ("SUP-002", "APAC", "quality", "high", "PCB solder-mask defect batch hold", "QA rejected 11% of batch #SZ-442 requiring re-work and delayed delivery.", "Supplier QA Audit", 28),
                ("SUP-005", "Middle East & Africa", "geopolitical", "critical", "Red Sea transit rerouting around Cape", "Carrier diversions extended average vessel transit time by 11–14 days.", "Global Freight Advisory", 19),
                ("SUP-005", "Middle East & Africa", "port_congestion", "high", "Jebel Ali transshipment delay", "Container dwell time exceeded 7 days during peak season surge.", "Port Watch Digest", 47),
                ("SUP-012", "Middle East & Africa", "financial", "high", "Working-capital covenant pressure", "Supplier disclosed temporary credit tightening affecting raw mineral procurement.", "Credit Risk Monitor", 33),
                ("SUP-008", "Latin America", "logistics", "medium", "Rail corridor maintenance slowdown", "Port-to-mine rail capacity reduced 20% for two weeks.", "LATAM Ops Brief", 75),
                ("SUP-004", "Europe", "quality", "medium", "Viscosity variance in specialty resin lot", "Minor spec deviation resolved via replacement shipment within 5 days.", "Internal QA Log", 94),
                ("SUP-007", "APAC", "port_congestion", "medium", "Yokohama air-cargo slot crunch", "Electronics peak export window reduced priority air-freight availability.", "Carrier Notice", 112),
                ("SUP-011", "Europe", "weather", "low", "Winter fog closure at Rotterdam terminal", "18-hour vessel berthing pause with minimal downstream impact.", "Port Watch Digest", 136),
            ]
            for scode, reg, etype, sev, title, desc, src, days_ago in events:
                db.add(
                    DisruptionEvent(
                        supplier_id=sup_by_code[scode].id,
                        region=reg,
                        event_type=etype,
                        severity=sev,
                        title=title,
                        description=desc,
                        source_name=src,
                        verified=True,
                        occurred_at=now - timedelta(days=days_ago),
                    )
                )
            db.commit()
            logger.info("Seeded %d verified disruption events.", len(events))

        # 7. Run initial ML scoring if model artifact is trained
        if risk_model_service.load():
            scored = batch_score_suppliers(db)
            logger.info("Scored %d suppliers using %s.", scored, risk_model_service.model_version)
        else:
            logger.warning("Skipping initial ML scoring (model not trained yet). Run `python -m app.ml.train`.")

        # 8. Ingest bundled sample disruption docs into pgvector (optional if embedding model downloads)
        docs_dir: Path = get_settings().data_path / "sample_docs"
        if docs_dir.exists():
            for md_file in sorted(docs_dir.glob("*.md")):
                text = extract_text_from_file(md_file)
                digest = compute_content_hash(text)
                if db.query(Document).filter(Document.content_hash == digest).first():
                    continue
                doc = Document(
                    title=md_file.stem.replace("_", " ").title(),
                    source_type="report",
                    source_name=md_file.name,
                    file_path=str(md_file),
                    status="pending",
                    content_hash=digest,
                )
                db.add(doc)
                db.commit()
                db.refresh(doc)
                logger.info("Ingesting sample doc '%s' into pgvector...", doc.title)
                ingest_document_background(doc.id, text)

        logger.info("Database seeding completed successfully.")
    finally:
        db.close()


if __name__ == "__main__":
    seed_all()
