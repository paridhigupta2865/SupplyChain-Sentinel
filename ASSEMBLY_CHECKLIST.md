# SupplyChain Sentinel — Assembly Checklist (Do It Yourself Guide)

Follow these exact steps in order so each layer builds cleanly on the last:

- [ ] **Phase 1 — Database & Config**
  - Copy `backend/.env.example` → `backend/.env` and set a strong `SECRET_KEY`.
  - Run `docker compose up -d` to launch PostgreSQL 16 + `pgvector`.
  - Confirm DB health with `docker ps`.

- [ ] **Phase 2 — Python Virtual Environment & Schema**
  - `cd backend` → `python -m venv .venv` → activate venv → `pip install -r requirements.txt`.
  - Run `python -m app.database.init_db` to enable `vector`, create all tables, and add the HNSW index.

- [ ] **Phase 3 — Offline ML Pipeline (Before Starting API)**
  - Run `python -m app.ml.generate_data` → inspect `data/raw/data_manifest.json` & `suppliers_training.csv`.
  - Run `python -m app.ml.train` → inspect `models/metrics.json` (compare Logistic Regression vs Random Forest vs XGBoost + global SHAP).

- [ ] **Phase 4 — Seed PostgreSQL & Vector Store**
  - Run `python -m app.database.seed`.
  - Verify demo admin login: `admin@sentinel.local` / `SentinelAdmin123!`.
  - Note: first run downloads `all-MiniLM-L6-v2` (~90 MB) to embed the 3 sample markdown reports into `pgvector`.

- [ ] **Phase 5 — Verify Backend API & Tests**
  - Run `pytest` inside `backend/`.
  - Start server: `uvicorn app.main:app --reload --port 8000`.
  - Open `http://localhost:8000/docs` and test `/api/v1/health`, `/api/v1/auth/login`, `/api/v1/suppliers`, and `/api/v1/rag/query`.

- [ ] **Phase 6 — Frontend Assembly**
  - Copy `frontend/.env.example` → `frontend/.env` (`VITE_API_BASE_URL=http://localhost:8000/api/v1`).
  - `cd frontend` → `npm install` → `npm run dev`.
  - Open `http://localhost:5173`, sign in with the seeded admin account, and trace each page back to the backend endpoint!

- [ ] **Phase 7 — Make It Yours (Extensions)**
  - Swap `suppliers_training.csv` with a public dataset (e.g. DataCo Supply Chain CSV).
  - Add `LLM_PROVIDER=gemini` (or `openai`/`anthropic`) + `LLM_API_KEY` in `backend/.env` for grounded LLM synthesis.
  - Deploy backend + Postgres via `render.yaml` and frontend via `frontend/vercel.json`.
