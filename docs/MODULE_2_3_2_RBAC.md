# Module 2.3.2 — Role-Based Access Control (RBAC) & Resource Ownership

> **Project:** SupportIQ — Agentic AI Customer Support Platform  
> **Branch:** `feat/module-2.3-auth-business-core`  
> **Related Docs:** [SECURITY.md](./SECURITY.md) | [API_CONTRACTS.md](./API_CONTRACTS.md) | [MODULE_2_3_1_AUTHENTICATION.md](./MODULE_2_3_1_AUTHENTICATION.md)

---

## 1. Authentication vs. Authorization

- **Authentication (Module 2.3.1):** Verifies *who* the caller is (`POST /api/v1/auth/login` -> JWT -> `get_current_user`).
- **Authorization (Module 2.3.2):** Verifies *what* the authenticated user is allowed to do (`require_roles`, `require_permissions`, `require_resource_owner`, `require_owner_or_allowed_roles`).
- **Source of Truth:** SupportIQ **never** trusts the JWT `role` claim alone; `get_current_user` loads `User` + `Role` from PostgreSQL once per request (cached by FastAPI `Depends()`), and all RBAC checks evaluate against live database state.

---

## 2. Role Definitions & Permission Matrix (Deny-by-Default)

| Capability / Permission | `customer` | `agent` | `admin` | Unknown Role |
|---|---:|---:|---:|---:|
| Read own profile (`profile:read_own`) | Yes | Yes | Yes | No |
| Read own orders & refunds (`order:read_own`, `refund:read_own`) | Yes | No | No | No |
| Read/write own conversations & feedback | Yes | No | No | No |
| Read/reply to own tickets | Yes | No | No | No |
| View/reply/resolve escalated tickets (`ticket:*_escalated`, `ticket:resolve`) | No | Yes | Yes | No |
| Manage knowledge base (`kb:manage`) | No | No | Yes | No |
| Run AI evaluations (`eval:run`) | No | No | Yes | No |

---

## 3. Authorization Architecture

```mermaid
flowchart TD
    Req["Incoming Request (Bearer JWT)"] --> Auth["get_current_user() (1 DB query: User + Role)"]
    Auth -- "Missing/Invalid JWT" --> R401["401 Unauthorized"]
    Auth -- "is_active = False" --> AudInact["record_isolated_audit_event(inactive)"] --> R403["403 Forbidden"]
    Auth -- "Active User" --> RBAC{"require_roles / require_permissions"}
    RBAC -- "Denied" --> AudPerm["record_isolated_audit_event(permission_denied)"] --> R403
    RBAC -- "Allowed" --> Own{"Owner-Scoped Query / Parent Check"}
    Own -- "Not Found / Other Owner" --> AudOwn["record_isolated_audit_event(ownership_denied)"] --> R404["404 Not Found"]
    Own -- "Authorized" --> Handler["Execute Route Handler"]
```

---

## 4. FastAPI Dependencies & Ownership Implementation

- **Dependencies (`backend/app/dependencies/authorization.py`):**
  - `require_roles(*allowed_roles)`, `require_permissions(*required_permissions)`
  - `require_customer`, `require_agent_or_admin`, `require_admin`
  - `require_resource_owner(OwnedResourceType, param_name="resource_id")`
  - `require_owner_or_allowed_roles(OwnedResourceType, allowed_roles=(...), param_name="resource_id")`
- **Ownership Scope (`backend/app/services/authorization_service.py`):**
  - `orders`, `refunds`, `conversations`, `tickets`: owner-scoped via `user_id == current_user.id`.
  - Nested resources: `messages` joins `conversations`; `feedback` joins `messages -> conversations` and checks both `Feedback.user_id` and `Conversation.user_id`; `ticket_messages` joins `tickets`.
- **HTTP Status Codes:** `401` (unauthenticated), `403` (authenticated but insufficient permission or inactive account), `404` (missing or hidden by ownership policy).

---

## 5. Audit Logging & Role Initialization

- **Isolated Audit Persistence:** `record_isolated_audit_event()` writes `authz.permission_denied`, `authz.ownership_denied`, and `authz.inactive_account_rejected` in an independent `AsyncSession`, ensuring denied events persist even when the request fails without committing unrelated pending changes.
- **Idempotent Reference Roles:** `ensure_reference_roles(db)` uses PostgreSQL `ON CONFLICT (name) DO NOTHING` for `customer`, `agent`, and `admin` without creating default privileged accounts or passwords.

---

## 6. Example Future Business Endpoint Integration

```python
@router.get("/orders/{resource_id}")
async def get_order(
    order: Annotated[Order, Depends(require_resource_owner(OwnedResourceType.ORDER))],
):
    return {"order_number": order.order_number, "status": order.status}
```

---

## 7. Testing Instructions (Windows PowerShell)

```powershell
.\.venv\Scripts\python.exe -m pytest backend\tests -v -c backend\pyproject.toml
.\.venv\Scripts\python.exe -m ruff check backend --config backend\pyproject.toml
.\.venv\Scripts\python.exe -m ruff format --check backend --config backend\pyproject.toml
```

---

## 8. Known Limitations

- Business endpoints (`/orders`, `/refunds`, `/tickets`, `/kb`, `/eval`) are not implemented yet (Module 2.3.2 provides the reusable RBAC/ownership layer and test-only verification routes).
- Fine-grained per-ticket assignment filtering (e.g., restricting an `agent` to only `assigned_agent_id` vs. any escalated ticket) will be finalized with ticket business workflows.
