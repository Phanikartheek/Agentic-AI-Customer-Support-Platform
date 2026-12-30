# Module 2.3.3 — Synthetic Data Generation & Database Population

> **Project:** SupportIQ — Agentic AI Customer Support Platform  
> **Branch:** `feat/module-2.3-auth-business-core`  
> **Dataset Policy:** 100% Synthetic Data Only (no real PII, no external LLM calls)  
> **Related Docs:** [DATABASE_DESIGN.md](./DATABASE_DESIGN.md) | [MODULE_2_3_2_RBAC.md](./MODULE_2_3_2_RBAC.md)

---

## 1. Dataset Architecture & Generation Strategy

The seeding pipeline lives in `backend/app/seeding/` with a CLI entrypoint at `backend/scripts/seed_data.py`.

- **Reproducibility:** Uses `Faker("en_IN")` + `random.Random(seed)` (default `seed=42`) and deterministic UUIDv5 IDs (`deterministic_uuid(...)`) so every run produces identical records.
- **Idempotency & Non-Destructive Safety:** Uses batched PostgreSQL `INSERT ... ON CONFLICT DO NOTHING` (`batch_size=1000`). Existing manual/smoke-test accounts and data are preserved; tables are never truncated or dropped.
- **Environment Protection:** `ensure_safe_seed_environment()` refuses to execute if `APP_ENV` is not in `{"local", "dev", "test"}` or if the target database name contains `prod` / `production`.
- **Financial & Temporal Integrity:** Order totals reconcile with `order_items` using `Decimal`, cumulative refunds never exceed `order.total_amount`, approved refunds compute `expected_settlement_at` using 5–7 business days, and all timestamps are chronologically consistent.

---

## 2. Dataset Profiles

| Profile | Customers | Agents | Admins | Products | Orders | Order Items | Refunds | Conversations | Messages | Tickets | Ticket Msgs | Feedback |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `small` | 20 | 3 | 1 | 25 | 40 | >=80 | 10 | 20 | >=100 | 10 | >=30 | 15 |
| `standard` | 1,000 | 20 | 2 | 500 | 5,000 | >=10,000 | 750 | 2,000 | >=10,000 | 500 | >=1,500 | 1,000 |
| `large` | 2,000 | 40 | 4 | 1,000 | 10,000 | >=20,000 | 1,500 | 4,000 | >=20,000 | 1,000 | >=3,000 | 2,000 |

---

## 3. Seed Execution Commands (Windows PowerShell)

```powershell
# Dry-run in-memory validation (no DB writes)
.\.venv\Scripts\python.exe backend\scripts\seed_data.py --profile small --seed 42 --dry-run
.\.venv\Scripts\python.exe backend\scripts\seed_data.py --profile standard --seed 42 --dry-run

# Populate local development PostgreSQL database (standard profile)
.\.venv\Scripts\python.exe backend\scripts\seed_data.py --profile standard --seed 42

# Validate existing PostgreSQL data quality without inserting
.\.venv\Scripts\python.exe backend\scripts\seed_data.py --validate-only
```

---

## 4. Deterministic Demo Scenarios Reference

All demo accounts use reserved domain `@shopease.synthetic` with passwords loaded from `.env` (`DEMO_CUSTOMER_PASSWORD`, `DEMO_AGENT_PASSWORD`, `DEMO_ADMIN_PASSWORD`):
- **Customer A:** `maya.demo@shopease.synthetic` (`customer`)
- **Customer B:** `arjun.demo@shopease.synthetic` (`customer`)
- **Support Agent:** `priya.agent@shopease.synthetic` (`agent`)
- **Administrator:** `marcus.admin@shopease.synthetic` (`admin`)

| Scenario | Identifier | Expected Business Outcome |
|---|---|---|
| 1. Delivered within return window | `ORD-DEMO-001` (Maya) | Clothing delivered 5d ago -> eligible (14d window) |
| 2. Delivered outside return window | `ORD-DEMO-002` (Maya) | Electronics delivered 10d ago -> ineligible (7d override) |
| 3. Shipped with tracking | `ORD-DEMO-003` (Maya) | `shipped` via `DTDC` (`DTDC-900003`) |
| 4. Cancelled order | `ORD-DEMO-004` (Maya) | `cancelled` |
| 5. Delayed shipment | `ORD-DEMO-005` (Maya) | `shipped`, `estimated_delivery_at` in the past |
| 6. Approved refund awaiting settlement | `REF-DEMO-001` (`ORD-DEMO-006`) | `approved`, `expected_settlement_at` = +6 business days |
| 7. Completed refund | `REF-DEMO-002` (`ORD-DEMO-007`) | `completed` |
| 8. Rejected refund | `REF-DEMO-003` (`ORD-DEMO-008`) | `rejected` with policy reason |
| 9. Non-returnable digital product | `ORD-DEMO-009` (`SKU-DEMO-DIGI-01`) | `digital`, `is_returnable = false` |
| 10. Open support ticket | `TKT-DEMO-001` (Maya) | `open`, assigned to `priya.agent@shopease.synthetic` |
| 11. Resolved support ticket | `TKT-DEMO-002` (Maya) | `resolved`, `resolved_at` populated |
| 12. Multiple orders for one customer | `ORD-DEMO-001`..`ORD-DEMO-009` | All belong to Maya |
| 13. Cross-customer ownership test | `ORD-DEMO-010` (Arjun) | Belongs to Arjun; hidden (`404`) from Maya |

---

## 5. Actual Verified Standard Dataset Counts (`supportiq` Dev DB)

- **Seed Duration:** `29.738s` (first run), `17.703s` (idempotent second run), `3.017s` (`--validate-only`)
- **Counts:** `roles: 3`, `users: 1024` (1,022 seeded + 2 preserved pre-existing synthetic users), `products: 500`, `orders: 5000`, `order_items: 12487`, `refunds: 750`, `conversations: 2000`, `messages: 10249`, `tickets: 500`, `ticket_messages: 1833`, `feedback: 1000`, `failures: []`.

---

## 6. Known Limitations & Troubleshooting

- **Missing `.env` Demo Passwords:** The CLI fails safely if `DEMO_CUSTOMER_PASSWORD`, `DEMO_AGENT_PASSWORD`, or `DEMO_ADMIN_PASSWORD` is missing or <8 characters.
- **No RAG Embeddings Seeded Yet:** `documents`, `document_chunks`, and `embeddings` are populated in Module 4 (RAG Engineering).
