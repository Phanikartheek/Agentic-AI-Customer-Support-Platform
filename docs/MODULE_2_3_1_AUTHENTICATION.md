# Module 2.3.1 — Authentication & JWT Guide

> **Project:** SupportIQ — Agentic AI Customer Support Platform  
> **Branch:** `feat/module-2.3-auth-business-core`  
> **Related Docs:** [SECURITY.md](./SECURITY.md) | [API_CONTRACTS.md](./API_CONTRACTS.md) | [MODULE_2_2_DATABASE_SETUP.md](./MODULE_2_2_DATABASE_SETUP.md)

---

## 1. Architecture Overview

Module 2.3.1 implements stateless Bearer JWT authentication backed by PostgreSQL `users` and `roles`, Argon2id password hashing (`pwdlib[argon2]`), `PyJWT` token signing/verification, sliding-window rate limiting, and persistent security audit logging (`audit_logs`).

### Authentication Workflow

```mermaid
sequenceDiagram
    actor C as Customer
    participant API as FastAPI (/api/v1/auth/*)
    participant RL as SlidingWindowRateLimiter
    participant Auth as auth_service + PyJWT/Argon2
    participant DB as PostgreSQL (users, roles, audit_logs)

    C->>API: POST /register (email, password, full_name)
    API->>RL: Check rate limit (IP + route)
    API->>Auth: register_customer()
    Auth->>DB: Assign default 'customer' role + Argon2 hash + audit_logs
    API-->>C: 201 Created (UserSummary, no password_hash)

    C->>API: POST /login (email, password)
    API->>RL: Check rate limit (IP + route)
    API->>Auth: authenticate_user()
    Auth->>DB: Verify Argon2 hash (or dummy hash) + write audit_logs
    Auth-->>C: 200 OK (JWT access_token, expires_in)

    C->>API: GET /me (Authorization: Bearer JWT)
    API->>Auth: decode_access_token() via PyJWT
    Auth->>DB: Load live User + Role + is_active
    API-->>C: 200 OK (UserSummary)
```

---

## 2. JWT Lifecycle & Security Controls

- **Algorithm & Claims:** `HS256` (configurable via `JWT_ALGORITHM`), requiring `sub` (user UUID), `role`, `iat`, `exp`, and `jti` (UUID).
- **Non-Blocking Password Hashing:** Argon2id hashing and verification execute in a bounded `ThreadPoolExecutor` (`max_workers=4`) so CPU-intensive hashing does not block the asyncio event loop; malformed stored hashes fail safely as `False` -> `401`.
- **Concurrent Registration Safety:** Duplicate-email checks are backed by PostgreSQL's `uq_users_email` constraint; concurrent race conditions catching `uq_users_email` return `409 Conflict` with a persisted `auth.register` (`denied`) audit log, while unrelated `IntegrityError`s are re-raised.
- **Live DB Verification:** Every `GET /api/v1/auth/me` (and future protected endpoints) decodes the JWT with `PyJWT` and queries PostgreSQL for the live `User.is_active` and `Role.name`—preventing stale JWT claims from granting access after deactivation or role changes.
- **Public Registration Hardening:** `RegisterRequest` uses `ConfigDict(extra="forbid")`, rejecting any injected `role` or `role_id` with `422`. The backend unconditionally assigns the `customer` role.
- **Constant-Cost Timing & Generic Errors:** Unknown emails execute `verify_dummy_password()`, and both unknown-email and wrong-password attempts return `401 Unauthorized` (`"Invalid email or password."`, `WWW-Authenticate: Bearer`).

---

## 3. Environment Configuration

Required variables in `.env` (see `.env.example`):
- `JWT_SECRET_KEY`: Long random secret (`>= 32` characters; enforced in production).
- `JWT_ALGORITHM=HS256`
- `JWT_ACCESS_TOKEN_EXPIRE_MINUTES=60`
- `AUTH_RATE_LIMIT_REQUESTS=10`
- `AUTH_RATE_LIMIT_WINDOW_SECONDS=60`

---

## 4. Audit Logging & Rate Limiting

- **Audit Persistence:** `auth.register` (`success`/`denied`) and `auth.login` (`success`/`denied`) are committed to `audit_logs` even when an authentication request fails and raises `401`/`403`/`409`.
- **Rate Limiting:** `SlidingWindowRateLimiter` tracks per-IP/per-route hits, periodically evicts expired/empty buckets to prevent unbounded memory growth, and returns `429 Too Many Requests` with `Retry-After`.

---

## 5. Swagger UI Testing

1. Start Uvicorn locally: `.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000`
2. Open `http://127.0.0.1:8000/docs`.
3. Call `POST /api/v1/auth/register` and `POST /api/v1/auth/login` to obtain `access_token`.
4. Click **Authorize** (HTTPBearer) and paste `<access_token>`, then call `GET /api/v1/auth/me`.

---

## 6. Remaining Limitations

- **In-Memory Rate Limiter:** `SlidingWindowRateLimiter` stores counters in process memory; it is not shared across multiple Uvicorn workers or containers and resets on restart (Redis-backed rate limiting is needed for multi-worker scaling).
- **Single-Token Lifecycle:** Refresh tokens, token revocation lists (`jti` blacklisting), and password reset flows are not in Module 2.3.1 scope.
- **Full RBAC Deferred:** Role-based route guards (`agent`, `admin`) and deterministic commerce endpoints are scoped for **Module 2.3.2**.
