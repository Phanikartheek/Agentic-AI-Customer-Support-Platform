# SupportIQ — REST API Reference

> **Project:** SupportIQ — Agentic AI Customer Support Platform
> **API Prefix:** `/api/v1` (plus root `/health`, `/health/ready`, `/metrics`)
> **Authentication:** Bearer JWT (`Authorization: Bearer <token>`) on protected routes
> **Related Docs:** [LLD.md](./LLD.md) | [DATABASE_DESIGN.md](./DATABASE_DESIGN.md) | [SECURITY.md](./SECURITY.md)

---

## 1. Common Conventions

- **Content-Type:** `application/json`.
- **Pagination:** Query params `?page=1&page_size=20` returning `items`, `page`, `page_size`, `has_more`.
- **Rate Limiting (In-Memory Sliding Window):**
  - Auth (`/api/v1/auth/register`, `/api/v1/auth/login`): `10 req/min` per IP (`AUTH_RATE_LIMIT_REQUESTS`).
  - AI Chat (`/api/v1/conversations/{id}/messages`): `20 req/min` per authenticated user (`CHAT_RATE_LIMIT_REQUESTS`).
  - Business APIs (`/api/v1/orders/*`, `/refunds/*`, `/tickets/*`): `60 req/min` per user/IP.
  - Exceeded limits return `429 Too Many Requests` with `Retry-After` header.
- **Standard Error Envelope:**
```json
{
  "error": {
    "code": "HTTP_ERROR",
    "message": "Human-safe error message.",
    "request_id": "req-uuid"
  }
}
```
- **HTTP Status Codes:** `200`, `201`, `401`, `403`, `404`, `409`, `422`, `429`, `503`.

---

## 2. Implemented Endpoints

### Health & Observability
| Method & Path | Auth / Role | Purpose |
|---|---|---|
| `GET /health`, `GET /api/v1/health` | Public | Application liveness metadata (`status`, `service`, `version`). |
| `GET /health/ready`, `GET /api/v1/health/ready` | Public | Database readiness (`SELECT 1`; `200` or `503`). |
| `GET /metrics` | `METRICS_SCRAPE_TOKEN` Bearer or `admin` JWT | Prometheus exposition text (`401` unauthenticated, `403` non-admin JWT). |

### Authentication (`/api/v1/auth`)
| Method & Path | Auth / Role | Request / Response Highlights |
|---|---|---|
| `POST /api/v1/auth/register` | Public | `RegisterRequest` (`email`, `password` >= 8 chars, `full_name`) -> `201` `RegisterResponse` (always assigns `customer` role). |
| `POST /api/v1/auth/login` | Public | `LoginRequest` (`email`, `password`) -> `200` `TokenResponse` (`access_token`, `token_type`, `user`). |
| `GET /api/v1/auth/me` | Any authenticated user | Live PostgreSQL lookup -> `200` `UserSummary`. |

### Conversations, AI Chat & Feedback (`/api/v1`)
| Method & Path | Auth / Role | Request / Response Highlights |
|---|---|---|
| `POST /api/v1/conversations` | `customer` | Creates isolated conversation -> `201` `ConversationSummaryResponse`. |
| `GET /api/v1/conversations` | `customer` | Lists own conversations (`PaginatedConversationsResponse`). |
| `GET /api/v1/conversations/{conversation_id}` | `customer` (owner) | Returns messages + persisted `feedback_rating` (`ConversationDetailResponse`). |
| `POST /api/v1/conversations/{conversation_id}/messages` | `customer` (owner) | `ChatMessageRequest` (`content`, optional `client_message_uuid`) -> `200` `ChatTurnResponse` (`intent`, `escalated`, `ticket_id`, `ticket_number`, `citations`). |
| `POST /api/v1/messages/{message_id}/feedback` | `customer` (owner) | `FeedbackCreateRequest` (`rating`: `1` or `-1`, optional `comment`) -> `201` `FeedbackResponse` (`409` on duplicate). |

### Commerce & Tickets (`/api/v1`)
| Method & Path | Auth / Role | Request / Response Highlights |
|---|---|---|
| `GET /api/v1/orders` | `customer` | Paginated own orders (`PaginatedOrdersResponse`). |
| `GET /api/v1/orders/{order_number}` | `customer` (owner) | `OrderDetailResponse` with line items (`404` for unowned/missing). |
| `POST /api/v1/orders/{order_number}/return-check` | `customer` (owner) | `ReturnCheckRequest` (`order_item_id`, `is_damaged`) -> `ReturnCheckResponse` (status-first deterministic rules). |
| `GET /api/v1/refunds/{refund_number}` | `customer` (owner) | `RefundStatusResponse` with 5–7 business-day `eta_from`/`eta_to` when `approved`/`processing`. |
| `GET /api/v1/tickets` | `customer` (own) / `agent`, `admin` (queue) | `PaginatedTicketsResponse`. |
| `GET /api/v1/tickets/{id}` | `customer` (owner) / `agent`, `admin` | `CustomerTicketDetailResponse` (omits `ai_summary`) for customers; `TicketDetailResponse` (includes `ai_summary`) for staff. |
| `POST /api/v1/tickets/{id}/replies` | `customer` (owner) / `agent`, `admin` | `TicketReplyRequest` -> `201` `TicketMessageResponse` (`409` if resolved). |
| `PATCH /api/v1/tickets/{id}/resolve` | `agent`, `admin` | `TicketResolutionRequest` (`resolution_note`) -> `200` `TicketSummaryResponse` (records customer-visible note & sets `resolved`). |

### Knowledge Base (`/api/v1/knowledge`)
| Method & Path | Auth / Role | Purpose |
|---|---|---|
| `POST /api/v1/knowledge/documents` | `admin` | Ingest/version & embed document (`201` `DocumentIngestResponse`). |
| `GET /api/v1/knowledge/documents` | `admin` | List active/inactive documents (`DocumentListResponse`). |
| `POST /api/v1/knowledge/documents/{document_id}/reindex` | `admin` | Re-embed chunks with configured embedding model. |
| `DELETE /api/v1/knowledge/documents/{document_id}` | `admin` | Soft-deactivate (`is_active=false`) or `hard_delete=true`. |
| `POST /api/v1/knowledge/search` | Any authenticated user | Hybrid `pgvector` + FTS search (`KnowledgeSearchResponse`). |

### Admin & Monitoring (`/api/v1/admin`)
| Method & Path | Auth / Role | Purpose |
|---|---|---|
| `GET /api/v1/admin/analytics` | `admin` | Real PostgreSQL counts, escalation rate, feedback avg, AI latency & token totals. |
| `GET /api/v1/admin/users` | `admin` | List users with roles and active status. |
| `PATCH /api/v1/admin/users/{user_id}/status` | `admin` | Activate or deactivate user account (audit-logged). |
| `GET /api/v1/admin/ai-logs` | `admin` | Recent `ai_execution_logs` telemetry rows. |
