"""Unit tests for inventory classification & cleaning helpers."""

from types import SimpleNamespace

from app.rag.cleaner import clean_text, compute_content_hash
from app.services.inventory_service import classify_inventory_status


def test_inventory_status_classification():
    stockout_item = SimpleNamespace(
        current_stock=40, safety_stock=60, reorder_point=120, max_stock=500, avg_daily_demand=15, lead_time_days=20
    )
    status, cover = classify_inventory_status(stockout_item)
    assert status == "stockout_risk"
    assert cover == 2.7

    low_item = SimpleNamespace(
        current_stock=100, safety_stock=50, reorder_point=120, max_stock=500, avg_daily_demand=8, lead_time_days=14
    )
    assert classify_inventory_status(low_item)[0] == "low_stock"

    over_item = SimpleNamespace(
        current_stock=650, safety_stock=50, reorder_point=120, max_stock=500, avg_daily_demand=10, lead_time_days=10
    )
    assert classify_inventory_status(over_item)[0] == "overstock"

    healthy_item = SimpleNamespace(
        current_stock=300, safety_stock=50, reorder_point=120, max_stock=500, avg_daily_demand=10, lead_time_days=10
    )
    assert classify_inventory_status(healthy_item)[0] == "healthy"


def test_rag_cleaner_dedup_hash_is_whitespace_invariant():
    h1 = compute_content_hash("Port congestion   in Kaohsiung\n\nadded 9 days.")
    h2 = compute_content_hash("port congestion in kaohsiung added 9 days.")
    assert h1 == h2
    assert clean_text("Hello\x00   world\r\n\r\n\r\ntest") == "Hello world\n\ntest"
