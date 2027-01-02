# SupportIQ — Database Design

> **Project:** SupportIQ — Agentic AI Customer Support Platform
> **Database Engine:** PostgreSQL 16 + `pgvector` extension (managed via SQLAlchemy 2.x + Alembic)
> **Data Policy:** 100% Synthetic Data Only
> **Related Docs:** [HLD.md](./HLD.md) | [LLD.md](./LLD.md) | [SECURITY.md](./SECURITY.md)

---

## 1. Entity-Relationship Diagram

### Diagram 4: Database ER Diagram

```mermaid
erDiagram
    roles ||--o{ users : "assigned_to"
    users ||--o{ orders : "places"
    users ||--o{ refunds : "owns"
    users ||--o{ conversations : "starts"
    users ||--o{ tickets : "raises_or_handles"
    users ||--o{ audit_logs : "triggers"
    orders ||--|{ order_items : "contains"
    products ||--o{ order_items : "referenced_in"
    orders ||--o{ refunds : "has"
    conversations ||--o{ messages : "has"
    conversations ||--o{ tickets : "escalates_to"
    conversations ||--o{ ai_execution_logs : "logs"
    tickets ||--o{ ticket_messages : "has"
    messages ||--o{ feedback : "receives"
    documents ||--|{ document_chunks : "split_into"
    document_chunks ||--|| embeddings : "vectorized_as"
```

---

## 2. Table Specifications (16 Required Tables)

### 2.1 `roles`
- **Purpose:** Defines RBAC roles (`customer`, `agent`, `admin`).
- **Columns:** `id` (UUID, PK), `name` (VARCHAR(32), UNIQUE, NOT NULL), `description` (TEXT), `created_at` (TIMESTAMPTZ).
- **Indexes:** Unique index on `name`.
- **Retention:** Permanent (system reference data).

### 2.2 `users`
- **Purpose:** Stores synthetic customer, agent, and admin accounts for mandatory authentication.
- **Columns:** `id` (UUID, PK), `role_id` (UUID, FK -> `roles.id`, NOT NULL), `email` (VARCHAR(255), UNIQUE, NOT NULL), `password_hash` (VARCHAR(255), NOT NULL), `full_name` (VARCHAR(120), NOT NULL), `is_active` (BOOLEAN, DEFAULT TRUE), `created_at` (TIMESTAMPTZ).
- **Indexes:** Unique index on `email`, index on `role_id`.
- **Retention:** Synthetic demo lifetime.

### 2.3 `products`
- **Purpose:** Synthetic ShopEase product catalog with return-category metadata.
- **Columns:** `id` (UUID, PK), `sku` (VARCHAR(64), UNIQUE, NOT NULL), `name` (VARCHAR(200), NOT NULL), `category` (VARCHAR(50), NOT NULL — `electronics`, `books`, `clothing`, `footwear`, `digital`, `other`), `price` (NUMERIC(10,2), NOT NULL, CHECK >= 0), `is_returnable` (BOOLEAN, NOT NULL), `specs_json` (JSONB), `stock_qty` (INTEGER, NOT NULL, CHECK >= 0), `created_at` (TIMESTAMPTZ).
- **Indexes:** Unique index on `sku`, index on `category`.
- **Retention:** Synthetic catalog lifetime.

### 2.4 `orders`
- **Purpose:** Synthetic customer orders for tracking and return eligibility.
- **Columns:** `id` (UUID, PK), `order_number` (VARCHAR(32), UNIQUE, NOT NULL), `user_id` (UUID, FK -> `users.id`, NOT NULL), `status` (VARCHAR(32), NOT NULL — `processing`, `shipped`, `delivered`, `cancelled`), `total_amount` (NUMERIC(10,2), NOT NULL, CHECK >= 0), `carrier` (VARCHAR(64)), `tracking_number` (VARCHAR(64)), `ordered_at` (TIMESTAMPTZ, NOT NULL), `delivered_at` (TIMESTAMPTZ, NULLABLE), `estimated_delivery_at` (TIMESTAMPTZ, NULLABLE).
- **Indexes:** Unique index on `order_number`, composite index `(user_id, ordered_at DESC)`.
- **Retention:** Synthetic demo lifetime.

### 2.5 `order_items`
- **Purpose:** Line items within an order (supports category-specific return checks).
- **Columns:** `id` (UUID, PK), `order_id` (UUID, FK -> `orders.id` ON DELETE CASCADE, NOT NULL), `product_id` (UUID, FK -> `products.id`, NOT NULL), `quantity` (INTEGER, NOT NULL, CHECK > 0), `unit_price` (NUMERIC(10,2), NOT NULL, CHECK >= 0), `category_snapshot` (VARCHAR(50), NOT NULL).
- **Indexes:** Index on `order_id`, index on `product_id`.
- **Retention:** Tied to `orders`.

### 2.6 `refunds`
- **Purpose:** Tracks refund requests and deterministic settlement timelines (5–7 business days after approval).
- **Columns:** `id` (UUID, PK), `refund_number` (VARCHAR(32), UNIQUE, NOT NULL), `order_id` (UUID, FK -> `orders.id`, NOT NULL), `user_id` (UUID, FK -> `users.id`, NOT NULL), `amount` (NUMERIC(10,2), NOT NULL, CHECK > 0), `status` (VARCHAR(32), NOT NULL — `requested`, `approved`, `processing`, `completed`, `rejected`), `reason` (TEXT), `approved_by_agent_id` (UUID, FK -> `users.id`, NULLABLE), `requested_at` (TIMESTAMPTZ, NOT NULL), `approved_at` (TIMESTAMPTZ, NULLABLE), `expected_settlement_at` (TIMESTAMPTZ, NULLABLE).
- **Indexes:** Unique index on `refund_number`, index on `(user_id, order_id)`.
- **Retention:** Synthetic demo lifetime.

### 2.7 `conversations`
- **Purpose:** Groups multi-turn chat messages for a customer session.
- **Columns:** `id` (UUID, PK), `user_id` (UUID, FK -> `users.id`, NOT NULL), `status` (VARCHAR(32), NOT NULL — `active`, `resolved`, `escalated`), `started_at` (TIMESTAMPTZ, NOT NULL), `last_message_at` (TIMESTAMPTZ, NOT NULL), `expires_at` (TIMESTAMPTZ, NOT NULL).
- **Indexes:** Index on `(user_id, last_message_at DESC)`, index on `expires_at` (for cleanup).
- **Retention:** **30 days** *(fictional project assumption; enforced via scheduled cleanup job on `expires_at`)*.

### 2.8 `messages`
- **Purpose:** Stores individual customer and AI messages in a conversation.
- **Columns:** `id` (UUID, PK), `conversation_id` (UUID, FK -> `conversations.id` ON DELETE CASCADE, NOT NULL), `sender_type` (VARCHAR(16), NOT NULL — `customer`, `ai`, `system`), `content` (TEXT, NOT NULL), `citations_json` (JSONB, NULLABLE), `client_message_uuid` (UUID, UNIQUE, NULLABLE — for idempotency), `created_at` (TIMESTAMPTZ, NOT NULL).
- **Indexes:** Composite index `(conversation_id, created_at ASC)`.
- **Retention:** **30 days** (cascades from `conversations`).

### 2.9 `tickets`
- **Purpose:** Escalated support tickets for human agent review, reply, and resolution.
- **Columns:** `id` (UUID, PK), `ticket_number` (VARCHAR(32), UNIQUE, NOT NULL), `conversation_id` (UUID, FK -> `conversations.id`, NOT NULL), `user_id` (UUID, FK -> `users.id`, NOT NULL), `assigned_agent_id` (UUID, FK -> `users.id`, NULLABLE), `order_id` (UUID, FK -> `orders.id`, NULLABLE), `category` (VARCHAR(50), NOT NULL), `escalation_reason` (VARCHAR(64), NOT NULL), `ai_summary` (TEXT, NOT NULL), `status` (VARCHAR(32), NOT NULL — `open`, `in_progress`, `resolved`), `priority` (VARCHAR(16), NOT NULL DEFAULT `normal`), `created_at` (TIMESTAMPTZ, NOT NULL), `resolved_at` (TIMESTAMPTZ, NULLABLE).
- **Indexes:** Index on `(status, created_at DESC)`, index on `user_id`, index on `assigned_agent_id`.
- **Retention:** **30 days** (or aligned with synthetic ticket archive policy).

### 2.10 `ticket_messages`
- **Purpose:** Human agent and customer replies inside an escalated ticket.
- **Columns:** `id` (UUID, PK), `ticket_id` (UUID, FK -> `tickets.id` ON DELETE CASCADE, NOT NULL), `sender_id` (UUID, FK -> `users.id`, NOT NULL), `sender_role` (VARCHAR(16), NOT NULL — `customer`, `agent`), `content` (TEXT, NOT NULL), `created_at` (TIMESTAMPTZ, NOT NULL).
- **Indexes:** Composite index `(ticket_id, created_at ASC)`.
- **Retention:** Tied to `tickets`.

### 2.11 `documents`
- **Purpose:** Master metadata for uploaded ShopEase policy & product knowledge base documents.
- **Columns:** `id` (UUID, PK), `title` (VARCHAR(255), NOT NULL), `doc_type` (VARCHAR(32), NOT NULL — `return_policy`, `shipping_policy`, `refund_policy`, `product_catalog`), `version` (INTEGER, NOT NULL DEFAULT 1), `source_filename` (VARCHAR(255)), `is_active` (BOOLEAN, NOT NULL DEFAULT TRUE), `uploaded_by` (UUID, FK -> `users.id`, NOT NULL), `created_at` (TIMESTAMPTZ, NOT NULL).
- **Indexes:** Index on `(doc_type, is_active)`.
- **Retention:** Active KB lifetime.

### 2.12 `document_chunks`
- **Purpose:** Text chunks of `documents` with PostgreSQL full-text search vector (`tsvector`).
- **Columns:** `id` (UUID, PK), `document_id` (UUID, FK -> `documents.id` ON DELETE CASCADE, NOT NULL), `chunk_index` (INTEGER, NOT NULL), `content` (TEXT, NOT NULL), `search_tsv` (TSVECTOR, GENERATED ALWAYS AS `to_tsvector('english', content)` STORED), `token_count` (INTEGER, NOT NULL), `metadata_json` (JSONB).
- **Indexes:** GIN index on `search_tsv`, unique index `(document_id, chunk_index)`.
- **Retention:** Tied to `documents`.

### 2.13 `embeddings`
- **Purpose:** Stores `pgvector` embeddings for `document_chunks` (generated by `gemini-embedding-001`).
- **Columns:** `id` (UUID, PK), `chunk_id` (UUID, FK -> `document_chunks.id` ON DELETE CASCADE, UNIQUE, NOT NULL), `model_name` (VARCHAR(64), NOT NULL), `embedding` (`VECTOR(768)`, NOT NULL), `created_at` (TIMESTAMPTZ, NOT NULL).
- **Indexes:** HNSW index on `embedding` using `vector_cosine_ops`.
- **Retention:** Tied to `document_chunks`.

### 2.14 `feedback`
- **Purpose:** Stores customer thumbs-up/down ratings and comments on AI messages.
- **Columns:** `id` (UUID, PK), `message_id` (UUID, FK -> `messages.id` ON DELETE CASCADE, UNIQUE, NOT NULL), `user_id` (UUID, FK -> `users.id`, NOT NULL), `rating` (SMALLINT, NOT NULL — `1` positive, `-1` negative), `comment` (TEXT, NULLABLE), `created_at` (TIMESTAMPTZ, NOT NULL).
- **Indexes:** Index on `rating`, index on `created_at`.
- **Retention:** **30 days** (cascades from `messages`).

### 2.15 `audit_logs`
- **Purpose:** Security and compliance trail for logins, order/refund access, KB changes, and ticket actions.
- **Columns:** `id` (UUID, PK), `actor_user_id` (UUID, FK -> `users.id`, NULLABLE), `action` (VARCHAR(64), NOT NULL), `resource_type` (VARCHAR(32), NOT NULL), `resource_id` (VARCHAR(64), NULLABLE), `outcome` (VARCHAR(16), NOT NULL — `success`, `denied`, `error`), `details_json` (JSONB), `ip_address` (VARCHAR(45)), `created_at` (TIMESTAMPTZ, NOT NULL).
- **Indexes:** Index on `(actor_user_id, created_at DESC)`, index on `(action, created_at DESC)`.
- **Retention:** **90 days** *(fictional project assumption; enforced via scheduled purge of rows older than 90 days)*.

### 2.16 `ai_execution_logs`
- **Purpose:** Observability and debugging log for every AI / LLM Gateway call.
- **Columns:** `id` (UUID, PK), `conversation_id` (UUID, FK -> `conversations.id` ON DELETE SET NULL, NULLABLE), `prompt_version` (VARCHAR(32), NOT NULL), `provider` (VARCHAR(32), NOT NULL — `gemini`, `openrouter`, `disabled`, `none`), `model_id` (VARCHAR(128), NOT NULL), `fallback_used` (BOOLEAN, NOT NULL DEFAULT FALSE), `intent` (VARCHAR(50)), `input_tokens` (INTEGER, NOT NULL DEFAULT 0), `output_tokens` (INTEGER, NOT NULL DEFAULT 0), `latency_ms` (INTEGER, NOT NULL), `validation_passed` (BOOLEAN, NOT NULL), `escalated` (BOOLEAN, NOT NULL DEFAULT FALSE), `error_message` (TEXT, NULLABLE), `created_at` (TIMESTAMPTZ, NOT NULL).
- **Indexes:** Index on `(created_at DESC)`, index on `(provider, fallback_used)`.
- **Retention:** **90 days** (aligned with audit/telemetry retention).

---

## 3. Migrations, Ownership Integrity & Concurrency Controls

- **Alembic Migrations (`backend/alembic/versions/`):**
  1. `57df5c18c613` — Initial schema with 16 tables, `pgvector` extension, HNSW vector index, and generated `tsvector` GIN index.
  2. `a6996798858e` — Enforces database-level customer ownership via composite unique constraints and composite foreign keys (`orders(id, user_id)` -> `refunds`/`tickets`, `conversations(id, user_id)` -> `tickets`).
  3. `d9a9976c452f` — Adds PostgreSQL trigger guarding `feedback` ownership when `messages` or `conversations` are updated.
- **Hybrid Search:** `document_chunks.search_tsv` (`GENERATED ALWAYS AS to_tsvector('english', content) STORED`) powers PostgreSQL `plainto_tsquery` lexical scoring alongside `embeddings.embedding` (`VECTOR(768)`) cosine distance.
- **Concurrency & Row Locks:**
  - `append_message` (`business.py`) acquires `SELECT ... FOR UPDATE` on `tickets` so concurrent replies cannot follow ticket resolution.
  - `create_or_get_escalation_ticket` (`escalation_service.py`) acquires `SELECT pg_advisory_xact_lock(hashtext(str(conversation.id)))` before checking for active tickets, preventing duplicate tickets and FK lock-upgrade deadlocks under concurrent requests.
