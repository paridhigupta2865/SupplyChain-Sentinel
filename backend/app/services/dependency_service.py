"""
Supplier dependency network & blast-radius analyzer.
Identifies:
- Single points of failure (SPOFs): single-source or no-backup suppliers with
  high downstream fan-out or critical dependent production units.
- Multi-hop downstream disruption propagation using BFS.
"""

from collections import defaultdict, deque

from sqlalchemy.orm import Session

from app.core.cache import app_cache
from app.models.supplier import Supplier, SupplierDependency
from app.services.supplier_service import get_latest_predictions_map


def build_dependency_graph(db: Session) -> dict:
    cached = app_cache.get("deps:graph")
    if cached is not None:
        return cached

    suppliers = db.query(Supplier).filter(Supplier.is_active.is_(True)).all()
    deps = db.query(SupplierDependency).all()
    pred_map = get_latest_predictions_map(db)

    supplier_by_id = {s.id: s for s in suppliers}
    outgoing: dict[int, list[SupplierDependency]] = defaultdict(list)
    for d in deps:
        outgoing[d.upstream_supplier_id].append(d)

    nodes: list[dict] = []
    unit_nodes: set[str] = set()
    edges: list[dict] = []
    critical_suppliers: list[dict] = []

    for s in suppliers:
        out_edges = outgoing.get(s.id, [])
        rev_at_risk = sum(e.revenue_at_risk_usd for e in out_edges)
        has_critical_edge = any(e.criticality in ("high", "critical") for e in out_edges)
        is_spof = (s.single_source or not s.backup_supplier_available) and (
            len(out_edges) >= 1 and (has_critical_edge or len(out_edges) >= 2)
        )
        pred = pred_map.get(s.id)
        nodes.append(
            {
                "id": f"sup-{s.id}",
                "supplier_id": s.id,
                "label": s.name,
                "node_type": "supplier",
                "tier": s.tier,
                "risk_category": pred.risk_category if pred else "unscored",
                "risk_probability": pred.risk_probability if pred else None,
                "is_single_point_of_failure": is_spof,
                "dependent_count": len(out_edges),
            }
        )
        if is_spof or rev_at_risk >= 250000:
            critical_suppliers.append(
                {
                    "supplier_id": s.id,
                    "code": s.code,
                    "name": s.name,
                    "region": s.region,
                    "is_single_point_of_failure": is_spof,
                    "dependent_count": len(out_edges),
                    "revenue_at_risk_usd": round(rev_at_risk, 2),
                    "risk_category": pred.risk_category if pred else "unscored",
                    "risk_probability": pred.risk_probability if pred else None,
                }
            )

    for d in deps:
        source_id = f"sup-{d.upstream_supplier_id}"
        if d.downstream_supplier_id and d.downstream_supplier_id in supplier_by_id:
            target_id = f"sup-{d.downstream_supplier_id}"
        else:
            target_id = f"unit-{d.dependent_unit}"
            if target_id not in unit_nodes:
                unit_nodes.add(target_id)
                nodes.append(
                    {
                        "id": target_id,
                        "supplier_id": None,
                        "label": d.dependent_unit,
                        "node_type": "unit",
                        "tier": 0,
                        "risk_category": None,
                        "risk_probability": None,
                        "is_single_point_of_failure": False,
                        "dependent_count": 0,
                    }
                )
        edges.append(
            {
                "id": d.id,
                "source": source_id,
                "target": target_id,
                "criticality": d.criticality,
                "dependency_weight": d.dependency_weight,
                "revenue_at_risk_usd": d.revenue_at_risk_usd,
            }
        )

    critical_suppliers.sort(
        key=lambda c: (c["is_single_point_of_failure"], c["revenue_at_risk_usd"]),
        reverse=True,
    )
    payload = {"nodes": nodes, "edges": edges, "critical_suppliers": critical_suppliers}
    app_cache.set("deps:graph", payload, ttl_seconds=60)
    return payload


def analyze_supplier_impact(db: Session, supplier_id: int) -> dict:
    """BFS traversal to quantify downstream disruption blast radius."""
    supplier = db.query(Supplier).filter(Supplier.id == supplier_id).first()
    if not supplier:
        raise ValueError(f"Supplier {supplier_id} not found")

    deps = db.query(SupplierDependency).all()
    suppliers_map = {s.id: s for s in db.query(Supplier).all()}

    outgoing: dict[int, list[SupplierDependency]] = defaultdict(list)
    for d in deps:
        outgoing[d.upstream_supplier_id].append(d)

    visited: set[int] = {supplier_id}
    queue = deque([supplier_id])
    affected_units: set[str] = set()
    affected_suppliers: set[str] = set()
    total_revenue = 0.0

    while queue:
        curr = queue.popleft()
        for edge in outgoing.get(curr, []):
            total_revenue += float(edge.revenue_at_risk_usd)
            affected_units.add(edge.dependent_unit)
            if edge.downstream_supplier_id and edge.downstream_supplier_id not in visited:
                visited.add(edge.downstream_supplier_id)
                ds = suppliers_map.get(edge.downstream_supplier_id)
                if ds:
                    affected_suppliers.add(ds.name)
                queue.append(edge.downstream_supplier_id)

    is_spof = (supplier.single_source or not supplier.backup_supplier_available) and (
        len(affected_units) > 0 or len(affected_suppliers) > 0
    )
    blast_score = min(
        100.0,
        round(
            20.0 * len(affected_units)
            + 18.0 * len(affected_suppliers)
            + (25.0 if is_spof else 0.0)
            + min(30.0, total_revenue / 50000.0),
            1,
        ),
    )
    return {
        "supplier_id": supplier.id,
        "supplier_name": supplier.name,
        "is_single_point_of_failure": is_spof,
        "affected_units": sorted(affected_units),
        "affected_suppliers": sorted(affected_suppliers),
        "total_revenue_at_risk_usd": round(total_revenue, 2),
        "blast_radius_score": blast_score,
    }
