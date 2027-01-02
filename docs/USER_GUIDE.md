# SupportIQ — User Guide

> **URL:** `http://127.0.0.1:5173/` (or `http://localhost:5173/`)
> **Demo Accounts:** `maya.demo@shopease.synthetic` (Customer), `arjun.demo@shopease.synthetic` (Customer), `priya.agent@shopease.synthetic` (Agent), `marcus.admin@shopease.synthetic` (Admin). Passwords are configured in `.env`.

---

## 1. Customer Portal (`/customer`)

- **AI Assistant Tab:**
  - Click **+ New Conversation** (or pick an existing thread) and ask about orders (`ORD-DEMO-001`), refunds (`REF-DEMO-001`), tickets (`TKT-DEMO-001`), return eligibility, or general ShopEase policies.
  - Rate helpfulness with **Yes (+1)** or **No (-1)**; feedback persists across page refreshes.
  - Requesting a human agent or reporting a damaged item automatically escalates the conversation, updates the sidebar status to `escalated`, and creates a support ticket.
- **Orders & Refunds Tabs:** View your orders, run **Check Return** on individual items, or check refund status and 5–7 business-day settlement ETAs.
- **Tickets Tab:** Select a ticket (**Viewing**) to inspect its status, priority, and customer-visible agent replies. Open tickets accept customer replies; resolved tickets show a closed notice with reply inputs hidden.

---

## 2. Support Agent Workspace (`/agent`)

- Filter the ticket queue by **Status** and **Priority**, then click a ticket to open it.
- Review the **Internal Escalation Summary (Staff Only)** card (`Customer Issue (Claimed)`, `Verified References`, `Verified Findings`, `Escalation Reason`, `Actions Taken`, `Recommended Next Action`) and verify against the transcript.
- **Send Reply:** Posts a customer-visible message to open/in-progress tickets (buttons disable while in flight to prevent duplicate submissions).
- **Resolve Ticket:** Posts your resolution summary as a customer-visible closing message and marks the ticket `resolved`.

---

## 3. Admin & Observability Console (`/admin`)

- **KPI & AI Telemetry:** Inspect live PostgreSQL conversation, escalation, ticket, feedback, AI latency, and token metrics.
- **Ingest Knowledge Document:** Submit a title, `doc_type`, and content to chunk, index (`tsvector` + `pgvector`), and activate new/updated policy documents.
- **Users & Access / AI Logs:** Activate or deactivate user accounts and inspect recent `ai_execution_logs`. If loading fails, use the **Retry** button in the error banner.

---

## 4. Session Outage Recovery

If the backend is temporarily unavailable when you refresh a protected page, SupportIQ preserves your session and displays **"SupportIQ is temporarily unable to connect to the server. Your session has been preserved. Please try again."** Click **Retry Session** once the backend is back online to resume without signing in again, or click **Sign Out** to clear your session.
