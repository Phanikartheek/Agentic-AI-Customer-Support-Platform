# Module 2.2 — PostgreSQL, pgvector, SQLAlchemy & Alembic Setup Guide

> **Project:** SupportIQ — Agentic AI Customer Support Platform  
> **Branch:** `feat/module-2.2-database`  
> **Database:** PostgreSQL 16.16 + `pgvector` 1.0.0 (`pgvector/pgvector:pg16`)  
> **Related Docs:** [DATABASE_DESIGN.md](./DATABASE_DESIGN.md) | [HLD.md](./HLD.md) | [SECURITY.md](./SECURITY.md)

---

## 1. Database Architecture

```mermaid
flowchart LR
    API["FastAPI Backend (Python 3.13)"] -->|"get_db() AsyncSession"| Pool["SQLAlchemy 2.1 AsyncEngine (asyncpg Pool)"]
    Pool -->|"localhost:5433 -> 5432"| PG[("supportiq-db-1 (PostgreSQL 16.16 + pgvector 1.0.0)")]
    PG --> Vol[("Named Docker Volume: supportiq_supportiq_data")]
    Alembic["Alembic Async Migrations"] -->|"alembic upgrade head"| PG
    Ready["GET /health/ready & /api/v1/health/ready"] -->|"SELECT 1"| Pool
```

---

## 2. Folder Structure (Module 2.2 Additions)

```text
B:\SupportIQ\
├── compose.supportiq.yaml          # PostgreSQL + pgvector container & named volume
├── backend/
│   ├── alembic.ini                 # Alembic config (asyncpg + path_separator=os)
│   ├── alembic/
│   │   ├── env.py                  # Async migration runner wired to app Settings & Base.metadata
│   │   ├── script.py.mako          # Migration template with pgvector import
│   │   └── versions/
│   │       └── 57df5c18c613_*.py   # Initial migration: pgvector extension + 16 tables
│   ├── app/
│   │   ├── db/
│   │   │   ├── base.py             # DeclarativeBase + constraint naming conventions
│   │   │   └── session.py          # AsyncEngine, pool config, get_db(), check_db_health()
│   │   └── models/
│   │       ├── __init__.py         # Exports all 16 ORM models
│   │       ├── user.py             # roles, users
│   │       ├── commerce.py         # products, orders, order_items, refunds
│   │       ├── conversation.py     # conversations, messages, tickets, ticket_messages, feedback
│   │       ├── knowledge.py        # documents, document_chunks (tsvector), embeddings (Vector 768)
│   │       └── audit.py            # audit_logs, ai_execution_logs
│   └── tests/
│       ├── test_database.py        # Constraints, cascades, pgvector, FTS, Alembic cycle
│       └── test_readiness.py       # /health/ready & /api/v1/health/ready (200 vs 503)
```

---

## 3. Docker Compose, PostgreSQL & pgvector Setup

- **Compose File:** `compose.supportiq.yaml` runs `pgvector/pgvector:pg16` as `supportiq-db-1`, mapping `127.0.0.1:5433` -> `5432` and mounting named volume `supportiq_supportiq_data` at `/var/lib/postgresql/data`.
- **Healthcheck:** `pg_isready -U supportiq -d supportiq` every 3s.
- **pgvector:** Enabled idempotently inside the initial Alembic migration via `CREATE EXTENSION IF NOT EXISTS vector;`.
- **Safety Rule:** Never run `docker compose down -v` (that deletes `supportiq_supportiq_data` and all data).

---

## 4. Environment Variables (`.env`)

Copy `.env.example` to `.env` (never commit `.env`):
- `POSTGRES_USER=supportiq`, `POSTGRES_DB=supportiq`, `POSTGRES_HOST=localhost`, `POSTGRES_PORT=5433`
- `POSTGRES_PASSWORD=<local_password>`
- `DATABASE_URL=postgresql+asyncpg://supportiq:<local_password>@localhost:5433/supportiq`
- Pool settings: `DB_POOL_SIZE=5`, `DB_MAX_OVERFLOW=10`, `DB_POOL_TIMEOUT=30`, `DB_POOL_RECYCLE=1800`, `DB_ECHO=false`

---

## 5. SQLAlchemy Workflow & Session Lifecycle

1. `create_app()` initializes one `AsyncEngine` (`create_db_engine`) and one `async_sessionmaker` (`create_session_factory`) inside FastAPI `lifespan`, storing them on `app.state` and disposing the engine on shutdown.
2. `get_db()` yields an `AsyncSession` per request, commits on success, rolls back on exception, and closes cleanly.
3. `check_db_health()` runs `SELECT 1` for `/health/ready` and `/api/v1/health/ready`, logging only the exception class name on failure (never DSNs or passwords).

---

## 6. Database Tables & Relationships (16 Tables)

- **Identity & RBAC:** `roles` -> `users`
- **Commerce:** `products`, `orders` (`user_id` -> `users.id`, `uq_orders_id_user_id`), `order_items` (`CASCADE` from `orders`), `refunds` (`user_id` and `approved_by_agent_id` -> `users.id`; composite FK `(order_id, user_id)` -> `orders(id, user_id)`)
- **Conversations & Escalations:** `conversations` (30d retention, `uq_conversations_id_user_id`) -> `messages` (`CASCADE`) -> `feedback` (`CASCADE`, `rating IN (-1, 1)`, trigger `trg_feedback_ownership_check` enforcing owner match); `tickets` (`user_id` and `assigned_agent_id` -> `users.id`; composite FKs to `conversations(id, user_id)` and `orders(id, user_id)`) -> `ticket_messages` (`CASCADE`)
- **Authorization Boundary Note:** Database composite foreign keys and triggers enforce **write-time** referential ownership integrity, **not** authenticated read authorization. Authenticated JWT validation, RBAC, and read-query scoping (`user_id == current_user.id`) will be implemented in **Module 2.3**.
- **RAG & Vectors:** `documents` -> `document_chunks` (`CASCADE`, generated `search_tsv` + GIN index) -> `embeddings` (`CASCADE`, `Vector(768)` + HNSW cosine index)
- **Audit & Telemetry (90d retention):** `audit_logs`, `ai_execution_logs`

---

## 7. Alembic Migration & Windows PowerShell Commands

```powershell
# Add Docker CLI to PATH for current session if needed
$env:PATH = "$env:PATH;C:\Users\DELL\AppData\Local\Programs\DockerDesktop\resources\bin"

# Start / verify PostgreSQL container (never use down -v)
docker compose -f compose.supportiq.yaml up -d
docker ps --filter name=supportiq-db-1

# Apply migrations & check for schema drift
Push-Location B:\SupportIQ\backend
..\.venv\Scripts\python.exe -m alembic upgrade head
..\.venv\Scripts\python.exe -m alembic current
..\.venv\Scripts\python.exe -m alembic check
Pop-Location

# Run all 30 tests + Ruff + pip check
.\.venv\Scripts\python.exe -m pytest backend\tests -v -c backend\pyproject.toml
.\.venv\Scripts\python.exe -m ruff check backend --config backend\pyproject.toml
.\.venv\Scripts\python.exe -m ruff format --check backend --config backend\pyproject.toml
.\.venv\Scripts\python.exe -m pip check
```

---

## 8. Backup, Recovery & Troubleshooting

- **Backup:** `docker exec supportiq-db-1 pg_dump -U supportiq -d supportiq > backups\supportiq_backup.sql`
- **Restore:** `Get-Content backups\supportiq_backup.sql | docker exec -i supportiq-db-1 psql -U supportiq -d supportiq`
- **Troubleshooting:**
  - *Docker not recognized:* Append `C:\Users\DELL\AppData\Local\Programs\DockerDesktop\resources\bin` to `$env:PATH`.
  - *Readiness returns `503`:* Verify `supportiq-db-1` is healthy and `DATABASE_URL` in `.env` uses port `5433` and `postgresql+asyncpg://`.
