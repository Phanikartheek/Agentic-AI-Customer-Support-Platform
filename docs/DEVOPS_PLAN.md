# SupportIQ — Deployment & Operations Guide

> **Project:** SupportIQ — Agentic AI Customer Support Platform
> **Scope:** Zero-cost local Docker Compose portfolio deployment (Windows PowerShell compatible; no public cloud provisioned).
> **Related Docs:** [HLD.md](./HLD.md) | [SECURITY.md](./SECURITY.md) | [TESTING_AND_VERIFICATION.md](./TESTING_AND_VERIFICATION.md)

---

## 1. Prerequisites (Windows PowerShell)

- **Docker Desktop** (WSL 2 backend enabled)
- **Python 3.13** (`python -m venv .venv`)
- **Node.js 22** & `npm` (for local frontend tests/Playwright)
- Local `.env` created from `.env.example` with non-placeholder values for `POSTGRES_PASSWORD`, `JWT_SECRET_KEY` (>= 32 chars), `GRAFANA_ADMIN_USER`, `GRAFANA_ADMIN_PASSWORD`, `METRICS_SCRAPE_TOKEN`, and demo passwords.

---

## 2. Docker Compose Architecture (`compose.full.yaml`)

All 5 services bind strictly to `127.0.0.1`:
1. `db` (`pgvector/pgvector:pg16`, port `5433->5432`, persistent volume `supportiq_data`).
2. `backend` (Python 3.13 + FastAPI + Uvicorn, port `8000->8000`, healthcheck `/health/ready`).
3. `frontend` (Node 22 build + Nginx 1.27 Alpine, port `5173->80`, proxies `/api/` and `/health` to `backend:8000`).
4. `prometheus` (`prom/prometheus:v3.2.1`, port `9090->9090`, scrapes `/metrics` using `METRICS_SCRAPE_TOKEN` Bearer token via `/tmp/metrics_token`).
5. `grafana` (`grafana/grafana:11.5.2`, port `3000->3000`, volume `grafana_data`).

*(For DB-only local backend development, `compose.supportiq.yaml` runs only `db` on `127.0.0.1:5433`.)*

---

## 3. Startup, Database Initialization & Seeding

```powershell
# Start / rebuild all 5 services (preserves supportiq_data & grafana_data volumes)
docker compose --env-file .env -f compose.full.yaml up -d --build
docker compose --env-file .env -f compose.full.yaml ps
```

Fresh database initialization (run on a new database; do **not** run destructive drops on existing data):
```powershell
Push-Location backend; ..\.venv\Scripts\python.exe -m alembic upgrade head; Pop-Location
.\.venv\Scripts\python.exe backend\scripts\seed_data.py --profile small
```
Knowledge ingestion is performed via `POST /api/v1/knowledge/documents` (Admin UI or script) using the 7 official documents in `backend/app/rag/corpus.py` (`SHOPEASE_KNOWLEDGE_DOCUMENTS`).

---

## 4. Service URLs & Health Checks

- **Frontend:** `http://127.0.0.1:5173/` (or `http://localhost:5173/`)
- **Backend Liveness / Readiness:** `http://127.0.0.1:8000/health` (`200`), `http://127.0.0.1:8000/health/ready` (`200` when PostgreSQL is reachable)
- **Swagger UI (`local`/`dev`/`test` only):** `http://127.0.0.1:8000/docs`
- **Prometheus Targets:** `http://127.0.0.1:9090/targets` (`supportiq-backend` should be `UP`)
- **Grafana Health:** `http://127.0.0.1:3000/api/health` (`200`)

---

## 5. Safe Shutdown & Troubleshooting

```powershell
# Stop containers safely while PRESERVING PostgreSQL and Grafana volumes
docker compose --env-file .env -f compose.full.yaml stop
# Or remove containers without -v (never use 'down -v' unless intentionally wiping data)
docker compose --env-file .env -f compose.full.yaml down
```

- **`GRAFANA_ADMIN_PASSWORD` or `METRICS_SCRAPE_TOKEN` missing:** Ensure `.env` defines both variables and pass `--env-file .env` to `docker compose`.
- **Stale browser bundle after frontend rebuild:** Hard-refresh (`Ctrl+Shift+R`) so the SPA reloads the latest hashed `/assets/index-*.js` from `index.html` (`Cache-Control: no-cache, no-store, must-revalidate`).
- **Temporary backend outage in UI:** `ProtectedRoute` preserves your session and displays **Retry Session** once `backend` returns to healthy (`200` on `/health/ready`).
