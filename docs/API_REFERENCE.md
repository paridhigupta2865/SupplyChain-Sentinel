# API Reference
Interactive OpenAPI docs are automatically served at `http://localhost:8000/docs` when running the backend.

Base prefix: `/api/v1`
- `GET /health`
- `POST /auth/register`, `POST /auth/login`, `GET /auth/me`
- `GET /dashboard/overview`
- `GET/POST /suppliers`, `GET/PUT/DELETE /suppliers/{id}`, `POST /suppliers/{id}/predict`, `GET /suppliers/{id}/explain`, `POST /suppliers/batch-score`
- `GET/POST /inventory`, `PUT /inventory/{id}`, `POST /inventory/movements`, `GET /inventory/anomalies`, `GET /inventory/{id}/forecast`
- `GET /dependencies/graph`, `GET /dependencies/impact/{supplier_id}`
- `GET /ml/metrics`, `GET /ml/global-importance`
- `GET/POST /disruptions`
- `GET/POST /rag/documents`, `DELETE /rag/documents/{id}`, `GET /rag/search`, `POST /rag/query`
