# SupportIQ — Deployment & Operations Plan (DevOps)

> **Project:** SupportIQ — Agentic AI Customer Support Platform  
> **Constraints:** Local Docker Compose, Windows PowerShell compatible, no AWS, no paid cloud infrastructure, no Ollama.  
> **Related Docs:** [HLD.md](./HLD.md) | [TECHNICAL_DECISIONS.md](./TECHNICAL_DECISIONS.md) | [ROADMAP.md](./ROADMAP.md)

---

## 1. Docker & Docker Compose Architecture

SupportIQ runs as a 5-service `docker-compose.yml` stack:
1. `db`: `pgvector/pgvector:pg16` (PostgreSQL 16 + `pgvector`, persistent named volume `pgdata`).
2. `backend`: Python 3.11 + FastAPI + Uvicorn (runs Alembic migrations on startup or via make/script).
3. `frontend`: React + TypeScript + Tailwind CSS (Vite dev server locally, Nginx static bundle in production-like container).
4. `prometheus`: Scrapes `backend:8000/metrics` every 15s.
5. `grafana`: Pre-provisioned dashboards connected to Prometheus.

---

## 2. Environments & Git Branching Strategy

- **Local Development:** Docker Compose on Windows (PowerShell scripts/commands) using `.env` (copied from `.env.example`).
- **Staging Environment (Simulated Local):** Separate `docker-compose.staging.yml` or profile running production-built frontend/backend containers with synthetic seed data and full Playwright + Pytest E2E suite.
- **Conceptual Future Production Architecture:** Not deployed in MVP (due to no-AWS / no-paid-cloud constraint), but the modular monolith cleanly supports future deployment to any container platform with managed PostgreSQL (`pgvector`), Redis cache, and paid LLM API tiers.
- **Git Branching:**
  - `main`: Protected, always-working branch.
  - Feature branches per module: `feat/module-2-backend-db`, `feat/module-3-llm-gateway`, etc., merged via PRs.

---

## 3. CI/CD Pipeline (GitHub Actions)

### Diagram 9: CI/CD Pipeline

```mermaid
flowchart LR
    A["Push / PR to main"] --> B["Lint & Type Check (ruff, mypy, tsc)"]
    B --> C["Unit & Integration Tests (pytest with mocked LLM)"]
    C --> D["Docker Image Build Check (backend + frontend)"]
    D --> E["Upload Test & Coverage Artifacts"]
```

---

## 4. Monitoring, Logging & Health Checks

### Diagram 10: Monitoring Architecture

```mermaid
flowchart LR
    B["FastAPI Backend (/metrics + JSON Logs)"] -->|Scrape every 15s| P["Prometheus"]
    P -->|PromQL Queries| G["Grafana Dashboards"]
    B -->|GET /api/v1/health| HC["Docker Healthcheck"]
```

- **Health Checks:** `GET /api/v1/health` verifies PostgreSQL connectivity and returns `200 OK` / `503 Service Unavailable`.
- **Logging:** Structured JSON logs (`timestamp`, `level`, `request_id`, `user_id`, `provider`, `latency_ms`) to stdout.
- **Prometheus & Grafana:** Track HTTP latency, 4xx/5xx rates, `supportiq_llm_fallback_total`, token consumption, and escalation counts.

---

## 5. Rollback, Backup, Incident Response & Cost

- **Rollback:** `git revert` + `docker compose up -d --build`; Alembic `alembic downgrade -1` for schema rollbacks.
- **Backup & Recovery:** `pg_dump` script to local `backups/` directory (gitignored) for synthetic DB snapshots.
- **Incident Response:** If Gemini Free API is down -> automatic OpenRouter fallback; if both fail -> safe static fallback + human escalation; inspect Grafana + `ai_execution_logs`.
- **Infrastructure Cost Estimation:** **\$0.00/month** for local Docker Compose + Gemini Free API + OpenRouter `:free` models (for 10-user demo).
