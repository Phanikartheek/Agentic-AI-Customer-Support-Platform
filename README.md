# SupportIQ — Agentic AI Customer Support Platform

> **Project Status:** **Module 1 Complete (Planning & Architecture Only)** — No application code, database, or infrastructure has been implemented yet.  
> **Fictional Business Context:** ShopEase E-Commerce (10,000 fictional daily support requests; MVP demo scoped to **10 simulated concurrent users** on free-tier infrastructure using **100% synthetic data**).

---

## Overview

SupportIQ is an end-to-end AI engineering portfolio project demonstrating how to take an AI-powered customer support platform from business discovery and system design to evaluation, containerization, and observability.

### Core Capabilities (Planned)
- Mandatory account authentication & strict customer data isolation (RBAC)
- Deterministic order tracking, refund status (5–7 business day settlement), and category-specific return eligibility (14d default; Electronics/Books 7d; Clothing/Footwear 14d; Digital non-returnable; damaged items -> human review)
- Hybrid RAG (`tsvector` + `pgvector` + CPU cross-encoder reranking) with source citations
- Controlled LangGraph workflow with deterministic output validation & human escalation
- Support agent dashboard (view, reply, resolve) & admin knowledge base management
- Custom AI/RAG evaluation suite (100 planned synthetic cases) & Prometheus/Grafana monitoring

---

## Planned Technology Stack

- **Backend:** Python 3.11, FastAPI, Pydantic, SQLAlchemy, Alembic
- **Database:** PostgreSQL 16 + `pgvector`
- **AI Layer:** Google Gemini Free API (primary), OpenRouter free models (fallback), `gemini-embedding-001`, LangGraph, CPU Cross-Encoder Reranker
- **Frontend:** React, TypeScript, Tailwind CSS
- **Testing & Observability:** Pytest, Playwright, Prometheus, Grafana, Docker Compose, GitHub Actions
- **Strict Constraints:** No Ollama, no paid APIs, no AWS/paid cloud, no mandatory GPU, synthetic data only.

---

## Documentation Index

| Document | Purpose |
|---|---|
| [BUSINESS_PROBLEM.md](./docs/BUSINESS_PROBLEM.md) | Business discovery, ShopEase context, pain points, rules, KPIs |
| [AI_FEASIBILITY.md](./docs/AI_FEASIBILITY.md) | Technical/economic feasibility, token math, PoCs, provider verification |
| [PRD.md](./docs/PRD.md) | Product requirements, user stories, MoSCoW, acceptance criteria |
| [HLD.md](./docs/HLD.md) | High-level system architecture & component interactions |
| [LLD.md](./docs/LLD.md) | Module layout, service interfaces, auth & request lifecycles |
| [DATABASE_DESIGN.md](./docs/DATABASE_DESIGN.md) | 16 PostgreSQL + `pgvector` tables, ER diagram, retention rules |
| [API_CONTRACTS.md](./docs/API_CONTRACTS.md) | REST endpoints (`/api/v1/*`), schemas, errors, rate limits |
| [AI_ARCHITECTURE.md](./docs/AI_ARCHITECTURE.md) | LLM gateway, RAG pipeline, LangGraph, guardrails, validation |
| [AI_EVALUATION.md](./docs/AI_EVALUATION.md) | Planned 100-case golden dataset & RAG/AI evaluation metrics |
| [SECURITY.md](./docs/SECURITY.md) | Auth, RBAC, data isolation, prompt injection defense, fallbacks |
| [DEVOPS_PLAN.md](./docs/DEVOPS_PLAN.md) | Docker Compose, CI/CD, Prometheus/Grafana, backups, runbooks |
| [TECHNICAL_DECISIONS.md](./docs/TECHNICAL_DECISIONS.md) | Architecture & technology trade-off comparisons |
| [ROADMAP.md](./docs/ROADMAP.md) | 10-module self-paced implementation plan |
| [LEARNING_GUIDE.md](./docs/LEARNING_GUIDE.md) | Beginner-friendly explanations & interview prep |
| [PROGRESS.md](./PROGRESS.md) | Current module status, completed/pending tasks, next step |
