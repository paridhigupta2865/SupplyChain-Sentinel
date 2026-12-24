# Architecture Notes
See the companion PDF guide (`SupplyChain-Sentinel-Architecture-and-Code-Guide.pdf`) for diagrams, request lifecycles, and design tradeoff analyses.

Core principle: **strict separation of concerns** — offline ML training never runs inside FastAPI request handlers; RAG ingestion runs in background tasks with SHA-256 deduplication; every chart reflects live PostgreSQL data.
