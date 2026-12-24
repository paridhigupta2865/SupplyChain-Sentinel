# Database Schema Summary
PostgreSQL 16 + `pgvector` extension (`Vector(384)` + HNSW cosine index).

Tables: `users`, `suppliers`, `supplier_dependencies`, `risk_predictions`, `inventory_items`, `inventory_movements`, `orders`, `disruption_events`, `documents`, `document_chunks`.
See `backend/app/models/` and the PDF guide for column types, indexes, and ER relationships.
