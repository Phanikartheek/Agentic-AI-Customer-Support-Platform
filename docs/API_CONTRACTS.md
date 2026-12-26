# SupportIQ — REST API Contracts

> **Project:** SupportIQ — Agentic AI Customer Support Platform  
> **API Versioning:** URL prefix `/api/v1` (breaking changes increment to `/api/v2`)  
> **Authentication:** Bearer JWT (`Authorization: Bearer <token>`) on all protected routes  
> **Related Docs:** [PRD.md](./PRD.md) | [LLD.md](./LLD.md) | [DATABASE_DESIGN.md](./DATABASE_DESIGN.md) | [SECURITY.md](./SECURITY.md)

---

## 1. Common Conventions

- **Content-Type:** `application/json` (except `POST /api/v1/kb/documents` which uses `multipart/form-data`).
- **Pagination:** Offset/limit query params `?limit=20&offset=0` (max `limit=100`, default `20`). Response envelope includes `items`, `total`, `limit`, `offset`.
- **Rate Limiting:** Per-user/IP sliding window (e.g., `30 req/min` on `/chat/messages`, `60 req/min` on read endpoints) returning `429 Too Many Requests` with `Retry-After` header.
- **Standard Error Envelope:**
```json
{
  "error": {
    "code": "RESOURCE_NOT_FOUND",
    "message": "Order not found for the authenticated user.",
    "request_id": "req_8f3a2c1b"
  }
}
```
- **HTTP Status Codes:** `200 OK`, `201 Created`, `400 Bad Request`, `401 Unauthorized`, `403 Forbidden`, `404 Not Found`, `422 Unprocessable Entity`, `429 Too Many Requests`, `503 Service Unavailable`.

---

## 2. Endpoint Summary

| Group | Method & Path | Auth / Role | Purpose |
|---|---|---|---|
| **Health** | `GET /api/v1/health` | Public | Liveness/readiness + DB check |
| **Auth** | `POST /api/v1/auth/register` | Public | Register synthetic customer account |
| **Auth** | `POST /api/v1/auth/login` | Public | Issue JWT access token |
| **Auth** | `GET /api/v1/auth/me` | Any Auth | Get current user profile & role |
| **Chat** | `POST /api/v1/chat/conversations` | `customer` | Start a new conversation |
| **Chat** | `GET /api/v1/chat/conversations` | `customer` | List own conversations (paginated) |
| **Chat** | `GET /api/v1/chat/conversations/{id}` | `customer` | Get conversation + messages |
| **Chat** | `POST /api/v1/chat/messages` | `customer` | Send message to SupportIQ AI |
| **Feedback** | `POST /api/v1/feedback` | `customer` | Submit rating (`1`/`-1`) + comment |
| **Orders** | `GET /api/v1/orders` | `customer` | List own orders (paginated) |
| **Orders** | `GET /api/v1/orders/{order_number}` | `customer` | Get order tracking details |
| **Orders** | `POST /api/v1/orders/{order_number}/return-check` | `customer` | Deterministic return eligibility check |
| **Refunds** | `GET /api/v1/refunds/{refund_number}` | `customer` | Get refund status & 5–7d ETA |
| **Tickets** | `GET /api/v1/tickets` | `agent`, `admin` (or own for `customer`) | List escalated tickets (paginated) |
| **Tickets** | `GET /api/v1/tickets/{id}` | `agent`, `admin`, owner | View ticket + AI summary + replies |
| **Tickets** | `POST /api/v1/tickets/{id}/replies` | `agent`, `admin`, owner | Post reply to ticket thread |
| **Tickets** | `PATCH /api/v1/tickets/{id}/resolve` | `agent`, `admin` | Mark escalated ticket resolved |
| **KB (Admin)** | `POST /api/v1/kb/documents` | `admin` | Upload & index policy/catalog doc |
| **KB (Admin)** | `GET /api/v1/kb/documents` | `admin` | List indexed documents |
| **KB (Admin)** | `DELETE /api/v1/kb/documents/{id}` | `admin` | Deactivate/delete document |
| **Eval (Admin)** | `POST /api/v1/eval/run` | `admin` | Trigger golden dataset eval run |

---

## 3. Key Request & Response Examples

### 3.1 `POST /api/v1/auth/login`
- **Validation:** `email` (valid email format), `password` (min 8 chars).
- **Request:**
```json
{
  "email": "maya.demo@shopease.synthetic",
  "password": "SyntheticPassword123!"
}
```
- **Response (`200 OK`):**
```json
{
  "access_token": "<jwt_token>",
  "token_type": "bearer",
  "expires_in": 3600,
  "user": {
    "id": "b1a7c2d0-1111-4444-8888-000000000001",
    "email": "maya.demo@shopease.synthetic",
    "role": "customer"
  }
}
```

### 3.2 `POST /api/v1/chat/messages`
- **Auth:** `customer` (`Bearer JWT`).
- **Validation:** `message` (1–2,000 chars, stripped), optional `conversation_id` (UUID), optional `client_message_uuid` (UUID for idempotency).
- **Request:**
```json
{
  "conversation_id": "c9f1e2a0-2222-4444-9999-000000000010",
  "message": "Where is my order ORD-10042?",
  "client_message_uuid": "7d1a0f9e-3333-4444-aaaa-000000000099"
}
```
- **Response (`200 OK`):**
```json
{
  "conversation_id": "c9f1e2a0-2222-4444-9999-000000000010",
  "message_id": "m1111111-0000-4444-8888-000000000002",
  "reply": "Your order ORD-10042 is currently in transit via FastShip (Tracking: FS-998123) and is estimated to arrive on 2026-12-28.",
  "intent": "order_tracking",
  "escalated": false,
  "ticket_id": null,
  "citations": [],
  "provider": "gemini",
  "validation_passed": true
}
```

### 3.3 `POST /api/v1/orders/{order_number}/return-check`
- **Auth:** `customer` (ownership enforced).
- **Request:**
```json
{
  "order_item_id": "oi-0001",
  "is_damaged": false
}
```
- **Response (`200 OK`):**
```json
{
  "order_number": "ORD-10042",
  "category": "electronics",
  "window_days": 7,
  "days_since_delivery": 9,
  "eligible": false,
  "requires_human_review": false,
  "reason": "Electronics must be returned within 7 days of delivery (category rule overrides 14-day default)."
}
```

### 3.4 `POST /api/v1/tickets/{id}/replies` & `PATCH /api/v1/tickets/{id}/resolve`
- **Auth:** `agent` or `admin` (customer may also reply to own open ticket).
- **Reply Request (`POST /replies`):**
```json
{
  "content": "Hi Maya, I have reviewed your damaged item photo note and approved a replacement shipment."
}
```
- **Resolve Request (`PATCH /resolve`):**
```json
{
  "resolution_note": "Replacement order issued by agent."
}
```
- **Resolve Response (`200 OK`):**
```json
{
  "ticket_id": "t-0001",
  "status": "resolved",
  "resolved_at": "2026-12-26T18:30:00Z"
}
```
