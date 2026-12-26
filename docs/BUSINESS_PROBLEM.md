# SupportIQ — Business Problem Analysis & Requirement Discovery

> **Project:** SupportIQ (AI-Powered Customer Support Platform)  
> **Client (Fictional):** ShopEase (E-Commerce)  
> **Stage:** 1 — Business Problem Analysis and Requirement Discovery  
> **Document Status:** Draft for Stakeholder Review  
> **Fact vs. Assumption Notice:** At this stage, the `B:\SupportIQ` workspace contains only an empty Git repository (verified fact). All ShopEase operational volumes, ticket distributions, team structures, and baseline performance figures in this document are **synthetic assumptions** unless explicitly marked as **Verified Fact** or **Engineering Constraint**.

---

## 1. Executive Summary

ShopEase, a fictional mid-to-large e-commerce retailer, handles approximately **10,000 customer support requests per day** *(fictional business assumption)*. Roughly **80% of this volume** consists of routine, structured inquiries—such as order tracking (3,000/day), refund status checks (2,000/day), return policy questions (1,500/day), and delivery information (1,500/day)—while the remaining **20%** involves product information, complaints, and edge cases. **Note:** Routine request share (~80%) is distinct from achievable automation rate; even within routine categories, edge cases, damaged-item claims, and low-confidence queries still require human escalation.

Furthermore, the **10,000 daily request volume is a fictional business context** and is **separate from actual free-tier infrastructure capacity**. The MVP is scoped for **10 simulated concurrent users** in a local/free-tier demo environment using Gemini Free API (primary) and OpenRouter free models (fallback), not 10,000 daily production requests.

Because human agents currently triage and answer these requests manually, ShopEase faces slow response times, inconsistent policy explanations, high agent burnout, and delayed handling of genuinely complex customer complaints.

**SupportIQ** is proposed as an AI-assisted customer support platform designed to:
- **Automate a realistic share of Tier-1 informational and lookup-assisted responses** using deterministic backend APIs, deterministic output validation, and a constrained LLM layer.
- **Enforce strict guardrails** so the AI is restricted from inventing order/refund data, never independently authorizes refunds, and never bypasses backend access control.
- **Escalate complex, emotional, or high-risk cases** (including damaged products) to human support agents who can view, reply to, and resolve tickets with full conversation context.

All performance improvements listed in this document are **proposed target KPIs, not measured results**.

---

## 2. Business Background

### 2.1 Company Profile *(Synthetic Assumption)*
ShopEase operates an online retail storefront selling consumer goods across multiple categories (apparel, electronics, home goods, accessories). As order volume has grown, customer support demand has scaled linearly, creating operational pressure on a fixed-size support team.

### 2.2 Daily Support Volume Breakdown *(Synthetic Assumption)*

| Inquiry Category | Daily Volume | Share of Total | Primary Nature |
|---|---:|---:|---|
| **Order Tracking** | 3,000 | 30.0% | Transactional lookup (order/shipment state) |
| **Refund Status** | 2,000 | 20.0% | Transactional lookup (payment/refund state) |
| **Return Policy** | 1,500 | 15.0% | Policy / knowledge retrieval + eligibility rules |
| **Delivery Information** | 1,500 | 15.0% | Policy + carrier/shipping ETA lookup |
| **Product Information** | 1,000 | 10.0% | Catalog / specification lookup |
| **Complaints** | 700 | 7.0% | High-emotion, dispute resolution, judgment required |
| **Others** | 300 | 3.0% | Miscellaneous, account issues, edge cases |
| **Total** | **10,000** | **100.0%** | — |

### 2.3 Strategic Drivers
ShopEase leadership wants to:
1. Reduce repetitive manual work for human support agents.
2. Improve first-response and resolution times for customers.
3. Deliver consistent, policy-accurate answers across all interactions.
4. Route complex, sensitive, or disputed issues smoothly to human agents.

---

## 3. Current Support Workflow

In the current *(assumed)* state, every incoming customer inquiry—regardless of complexity—enters a shared manual support queue. Agents must read the message, manually look up order/refund/policy records across internal tools, compose a reply from memory or static templates, and manually escalate edge cases.

### Existing Customer Support Workflow Diagram

```mermaid
flowchart TD
    A["Customer Submits Support Request"] --> B["Request Enters Shared Manual Queue"]
    B --> C["Human Agent Picks Next Ticket"]
    C --> D["Agent Reads Message and Identifies Intent"]
    D --> E{"Requires Order or Refund Data?"}
    E -- "Yes" --> F["Agent Manually Searches Order and Payment Systems"]
    E -- "No" --> G["Agent Checks Internal Policy Docs or Catalog"]
    F --> H{"Complex Complaint or Exception?"}
    G --> H
    H -- "Yes" --> I["Manual Escalation to Senior Agent or Supervisor"]
    I --> J["Supervisor Reviews History and Resolves Manually"]
    H -- "No" --> K["Agent Types Manual Reply Using Templates"]
    K --> L["Customer Receives Delayed Response"]
    J --> L
```

---

## 4. Problem Statement

ShopEase's customer support operation is bottlenecked by **manual handling of ~8,000–9,000 repetitive daily inquiries** (order tracking, refund status, return policy, delivery, and basic product questions). Because human agents spend most of their capacity on routine lookups and copy-paste policy explanations:

1. **Customers wait too long** for simple, factual answers that already exist in ShopEase databases and policy documents.
2. **Answers vary by agent**, leading to policy contradictions (e.g., inconsistent return window interpretations).
3. **Complex complaints (700/day)** get buried behind high-volume Tier-1 tickets, worsening customer frustration and churn risk.
4. **Operational cost scales poorly** with order growth, as handling 10,000+ daily tickets manually requires continuous headcount expansion.

---

## 5. Root Cause Analysis

| Root Cause | Description | Impact |
|---|---|---|
| **No Automated Tier-1 Triage** | All 10,000 daily requests enter the same human queue without intent classification or self-service resolution. | High-volume simple tickets block urgent complaints. |
| **Disconnected Knowledge & Order Lookups** | Agents must manually cross-reference order systems, refund logs, and policy documents. | Slow Average Handle Time (AHT) and context-switching errors. |
| **Lack of Deterministic Rule Enforcement** | Return/refund eligibility rules are interpreted manually by individual agents rather than computed by code. | Inconsistent policy answers and accidental policy exceptions. |
| **Unstructured Escalation** | Escalations happen ad hoc without standardized summaries, sentiment flags, or reason codes. | Senior agents waste time re-reading threads and re-asking customers for details. |

---

## 6. Business Objectives

1. **Deflect & Automate Routine Inquiries:** Automatically resolve well-defined Tier-1 requests (tracking, refund status, policy, delivery, basic product info) using grounded data and deterministic rules.
2. **Accelerate Response Times:** Provide near-instant initial responses for automated inquiries while freeing human agents to respond faster to complaints.
3. **Maximize Policy & Data Accuracy:** Ground responses in verified database/policy records and apply **deterministic output validation** (for order IDs, monetary amounts, delivery dates, and refund status) alongside deterministic eligibility calculations to *substantially reduce*—though not completely eliminate—LLM hallucination risk.
4. **Preserve Human Judgment Where It Matters:** Escalate complaints, disputed refunds, low-confidence queries, and policy exceptions to human agents with structured context.
5. **Operate Within Zero-Paid-Infrastructure Constraints:** Deliver the MVP using synthetic data, Gemini Free API (primary), OpenRouter free models (fallback), and no paid cloud services or Ollama.

---

## 7. Stakeholder Analysis

| Stakeholder | Role / Interest | Key Concerns | Success Criteria |
|---|---|---|---|
| **ShopEase Customers** | End users seeking fast, accurate help | Long wait times, repeating info, wrong order/refund answers | Fast, accurate, polite answers; easy reach to human for complaints |
| **Support Agents (Tier 1 & Tier 2)** | Daily operators handling escalated and complex tickets | Fear of messy handoffs, bad AI answers creating angrier customers | Fewer repetitive tickets; clean escalation summaries |
| **Support Operations Manager** | Owns SLAs, staffing, CSAT, and escalation queues | Queue backlogs, inconsistent policy compliance, SLA breaches | Higher deflection rate, lower AHT, maintained/improved CSAT |
| **Engineering / AI Architecture Team** | Designs, builds, and maintains SupportIQ | Hallucinations, LLM rate limits (free tiers), access control, maintainability | Clean separation of LLM vs. deterministic code; resilient fallback |
| **Security & Compliance Lead** | Protects customer PII and financial integrity | Unauthorized data access, AI issuing refunds, PII leakage to external LLMs | Backend RBAC/auth enforcement; zero autonomous refunds; PII minimization |

---

## 8. User Personas

### Persona 1: Maya — The Impatient Online Shopper (End Customer)
- **Context:** Ordered a gift 5 days ago; tracking link hasn't updated.
- **Goal:** Wants to know *exactly* where her package is and when it will arrive, in under 30 seconds.
- **Frustration:** Waiting 12+ hours for an email reply or getting a generic FAQ link instead of her actual order status.

### Persona 2: David — The Frustrated Returner (End Customer, Escalation Path)
- **Context:** Received a damaged item and wants a refund/replacement immediately.
- **Goal:** Wants acknowledgement, a clear resolution path, and a human who can authorize an exception or replacement.
- **Frustration:** Being trapped in a chatbot loop that repeats generic return policies when his item arrived broken.

### Persona 3: Priya — Customer Support Specialist (Human Agent)
- **Context:** Handles ~60–80 complex tickets per shift.
- **Goal:** Wants to focus on solving real problems (complaints, carrier disputes, damaged goods) without spending half her day answering *"Where is my order?"*.
- **Needs from SupportIQ:** A concise escalation brief (customer intent, order ID, what the AI already checked, and sentiment/reason for escalation).

### Persona 4: Marcus — Support Operations Lead (Admin / Manager)
- **Context:** Monitors daily ticket volume (10,000/day), escalation rates, and policy accuracy.
- **Goal:** Needs visibility into category trends, fallback/escalation rates, and assurance that AI never makes unauthorized promises.

---

## 9. Customer Pain Points

1. **Slow First Response Time (FRT):** Simple status checks wait behind complex tickets in a manual queue.
2. **Inconsistent Policy Information:** Different agents give different answers on return windows, restocking rules, or shipping cutoffs.
3. **Repetitive Verification:** Customers must restate order numbers and issue details when transferred between agents.
4. **Lack of Transparency on Refunds:** Customers asking *"Where is my refund?"* do not get clear stage-by-stage status (initiated, processing, bank settlement window).
5. **Chatbot Frustration Risk:** Customers fear being stuck with an AI that guesses answers or blocks access to a human when something goes wrong.

---

## 10. Current System vs Proposed System

| Dimension | Current System *(Assumed)* | Proposed System (SupportIQ) |
|---|---|---|
| **Intake & Triage** | Manual reading by human agents in FIFO queue | Automated intent classification & routing |
| **Order & Refund Lookups** | Agent manually searches internal dashboards | Authenticated backend API queries synthetic DB deterministically |
| **Policy & Product Answers** | Agent memory / manual doc search | Grounded retrieval (RAG/structured lookup) over verified policy & catalog docs |
| **Calculations (Windows, Dates, Totals)** | Manual mental math / spreadsheet checks | 100% deterministic backend business logic (category rules override default 14-day window) |
| **Output Verification** | Manual agent proofreading | Deterministic output validator checks order IDs, monetary amounts, delivery dates, and refund status before delivery |
| **Refund Authorization** | Human agent | **Human agent only** (AI strictly prohibited from authorizing refunds) |
| **LLM Usage** | None | Gemini Free API (primary) + OpenRouter free models (fallback) for NLU & grounded response drafting |
| **Escalation Handoff** | Unstructured ticket transfer | Automated escalation with structured summary, reason code, and transcript; human agents can view, reply, and resolve |

### Proposed AI-Assisted Support Workflow Diagram

```mermaid
flowchart TD
    A["Customer Submits Message in SupportIQ"] --> B["Backend Authenticates Mandatory Account Session and Enforces Access Control"]
    B --> C["Intent and Risk Classifier"]
    C --> D{"High-Risk Intent? (Complaint, Damaged Item, Refund Auth)"}
    D -- "Yes" --> E["Generate Structured Escalation Summary"]
    E --> F["Route to Human Agent Queue (View, Reply, Resolve)"]
    D -- "No" --> G{"Requires Customer Order or Refund Data?"}
    G -- "Yes" --> H["Deterministic Backend Service Queries Synthetic DB"]
    H --> I{"Record Found and Authorized?"}
    I -- "No" --> E
    I -- "Yes" --> J["Deterministic Rules Compute Category Return Window or Refund ETA"]
    G -- "No" --> K["Retrieve Grounded Policy or Product Knowledge"]
    J --> L["LLM Formats Grounded Response (Gemini Free API, Fallback OpenRouter)"]
    K --> L
    L --> M{"Deterministic Output Validator Passes? (Order ID, Amount, Date, Status)"}
    M -- "No" --> E
    M -- "Yes" --> N["Deliver Response to Customer"]
    N --> O{"Customer Requests Human or Unresolved?"}
    O -- "Yes" --> E
    O -- "No" --> P["Mark Inquiry Resolved and Log Metrics"]
```

---

## 11. Business Use Cases

| Use Case ID | Name | Daily Volume *(Assumed)* | Actor | Flow Summary |
|---|---|---:|---|---|
| **UC-01** | **Order Tracking Inquiry** | 3,000 | Authenticated Customer | Customer logs in (mandatory auth) and asks for order status. Backend verifies ownership, fetches synthetic order/shipment record, and AI presents verified status & tracking info validated deterministically. |
| **UC-02** | **Refund Status Inquiry** | 2,000 | Authenticated Customer | Customer logs in (mandatory auth) and asks about a pending refund. Backend fetches refund state & deterministic 5–7 business day settlement ETA; AI explains current stage without authorizing new refunds. |
| **UC-03** | **Return Policy Guidance** | 1,500 | Authenticated Customer | Customer asks if/how an item can be returned. System retrieves official return policy; for order-specific checks (mandatory auth), deterministic code applies category-specific windows (overriding the 14-day default) and routes damaged items to humans. |
| **UC-04** | **Delivery Information** | 1,500 | Authenticated Customer | Customer asks about shipping methods, cutoff times, or delivery regions. System answers strictly from verified shipping policy data. |
| **UC-05** | **Product Information** | 1,000 | Authenticated Customer | Customer asks about specs, sizing, stock, or compatibility. System retrieves verified synthetic product catalog attributes. |
| **UC-06** | **Complaint Handling & Escalation** | 700 | Customer + Human Agent | Customer reports damaged goods, missing package, or poor service. System detects complaint/negative sentiment, acknowledges empathetically, and escalates with context to human queue. |
| **UC-07** | **Other / Unclassified Inquiries** | 300 | Customer + Human Agent | Ambiguous or out-of-domain requests trigger clarification or safe escalation to a human agent. |

---

## 12. AI vs Deterministic Programming Decisions

A core architectural principle of SupportIQ is **never using an LLM for tasks that deterministic code should own**.

| Capability | Approach | Rationale |
|---|---|---|
| **User Authentication & Authorization** | **Deterministic Backend** | Mandatory account authentication is enforced in backend code; LLM prompts never control data access. |
| **Order & Refund Database Queries** | **Deterministic Backend** | Exact SQL/API lookups retrieve grounded order IDs, amounts, dates, and statuses from synthetic DB. |
| **Return Window & Eligibility Math** | **Deterministic Logic** | Date arithmetic and category overrides (14-day default; Electronics 7d; Clothing 14d; Footwear 14d; Books 7d; Digital non-returnable; damaged -> human review) must be 100% reproducible. |
| **Deterministic Output Validation** | **Deterministic Backend** | Post-generation validator verifies that any `order_id`, monetary amount, delivery date, or refund status in the LLM response matches the retrieved DB record before sending to the user. |
| **Refund Approval / Money Movement** | **Human-Only + Deterministic Workflow** | Engineering constraint: AI must **never** independently authorize refunds. |
| **Intent Classification** | **Hybrid (Rules + LLM)** | Fast keyword/regex rules for obvious patterns + LLM classification for natural language phrasing. |
| **Policy & Product Retrieval** | **Deterministic Search / RAG** | Grounding ensures the LLM only cites verified policy/catalog chunks. |
| **Natural Language Understanding & Response Drafting** | **LLM (Gemini Free / OpenRouter Free)** | Handles varied customer phrasing, tone, and clear summarization of verified facts. |
| **Escalation Triggering** | **Deterministic Rules + LLM Signals** | Hard rules (e.g., explicit "talk to human", complaint keywords, API failure, low confidence) guarantee safe handoff. |

---

## 13. Available Data and Data Requirements

### 13.1 Current State *(Verified Fact)*
- No production data, customer records, or knowledge base files exist yet in `B:\SupportIQ`.

### 13.2 Required Synthetic Datasets (To Be Designed in Later Stages)
Per project constraints, **only synthetic data** will be used:
1. **Synthetic Customer Profiles:** `customer_id`, name (synthetic), email (synthetic), account tier.
2. **Synthetic Orders & Shipments:** `order_id`, `customer_id`, order date, items, total amount, order status (`processing`, `shipped`, `delivered`, `cancelled`), carrier, tracking number, delivery date.
3. **Synthetic Refunds:** `refund_id`, `order_id`, `customer_id`, amount, status (`requested`, `approved_by_agent`, `processing`, `completed`, `rejected`), initiated date, expected settlement date.
4. **Synthetic Product Catalog:** `product_id`, title, category, price, specs, warranty, returnable flag, stock status.
5. **ShopEase Knowledge Base (Synthetic Policies):**
   - Return & Exchange Policy
   - Shipping & Delivery Policy
   - Refund Processing Timelines
   - Escalation & Complaint Guidelines
6. **Synthetic Evaluation Dataset:** Labeled sample queries across all 7 categories (including adversarial prompts, out-of-scope requests, and multi-turn complaints) to test accuracy and guardrails.

---

## 14. Business KPIs and Proposed Success Metrics

> **Important:** All metrics below are **proposed target KPIs** for evaluating SupportIQ once built—**they are NOT measured or achieved results**. Baseline metrics are fictional assumptions for planning purposes. Note also that the **routine request percentage (~80%–90%)** is separate from the **achievable automation rate**, because edge cases, damaged-item claims, and low-confidence queries within routine categories still require human handling.

| Metric | Assumed Baseline | Proposed Target KPI *(Not Measured)* | Measurement Method |
|---|---:|---:|---|
| **Achievable Tier-1 Automation (Deflection) Rate** | 0% | **50% – 65%** of eligible Tier-1 tickets *(vs. ~80%–90% routine share)* | % of tracking/refund-status/policy/delivery/product chats resolved without human escalation |
| **First Response Time (FRT) — AI-Handled** | Hours *(assumed)* | **< 5 seconds** | Timestamp delta from user message to AI response |
| **Order/Refund Output Validation Pass Rate** | N/A | **>= 99.5%** (target; residual risk remains) | Automated deterministic output validator checking order IDs, amounts, delivery dates, and refund status against synthetic DB |
| **Unauthorized Refund Rate** | N/A | **0%** | Backend audit logs (AI has no refund-authorization endpoint/permission) |
| **Escalation Precision (Complaints & Damaged Items)** | Manual triage | **>= 95%** routed to humans | Evaluation against labeled synthetic complaint/damaged-item test set |
| **LLM Fallback Availability** | N/A | **>= 99%** response completion | Successful switch from Gemini Free API to OpenRouter free tier on rate limit/error |
| **Customer Satisfaction (CSAT — Synthetic/UAT)** | Assumed < 75% | **>= 85%** positive rating in UAT | Post-chat feedback prompt during testing |

---

## 15. Constraints and Assumptions

### 15.1 Engineering & Operational Constraints *(Mandatory)*
1. **Synthetic Data Only:** No real customer PII, payment data, or production e-commerce records.
2. **Primary LLM:** Google **Gemini Free API**.
3. **Fallback LLM:** **OpenRouter free models**.
4. **No Ollama:** Local model hosting via Ollama is explicitly excluded.
5. **No Paid Cloud Infrastructure:** Must run locally or on free-tier resources without paid cloud hosting, managed vector DBs, or paid APIs.
6. **No Hallucinated Order Data:** AI must never invent order IDs, statuses, dates, or amounts.
7. **No Autonomous Refunds:** AI must never approve, trigger, or promise unauthorized refunds.
8. **Backend-Enforced Access Control:** All data access checks must happen in backend code, not via LLM prompts.
9. **Deterministic Business Calculations:** Dates, eligibility, and financial figures must be computed deterministically.

### 15.2 Fictional Project Business Assumptions *(Unverified / Synthetic)*
The following assumptions define the fictional ShopEase business scenario and MVP demo scope. **They are separate from actual free-tier infrastructure capacity**:

1. **Fictional Daily Business Volume vs. Demo Capacity:** ShopEase's ~10,000 requests/day is a fictional business context; actual free-tier infrastructure (Gemini Free API + OpenRouter free models) **cannot** sustain 10,000 daily production requests. The MVP's initial demo concurrency target is **10 simulated users**.
2. **Mandatory Account Authentication:** Customers must authenticate into an account before accessing any personal order, shipment, or refund data.
3. **Return Eligibility Rules (Category Rules Override Default):**
   - Default return window: **14 days** from delivery.
   - **Electronics:** 7 days from delivery.
   - **Clothing:** 14 days from delivery.
   - **Footwear:** 14 days from delivery.
   - **Books:** 7 days from delivery.
   - **Digital products:** **Non-returnable**.
   - **Damaged products:** Require **human review** (never auto-approved or auto-rejected by AI).
4. **Refund Settlement Timeline:** **5–7 business days** after human approval.
5. **Human Agent Capabilities:** Human agents can **view, reply to, and resolve** escalated tickets in the agent queue.
6. **Data Retention (Synthetic):**
   - Synthetic conversation retention: **30 days**.
   - Synthetic audit log retention: **90 days**.
7. **Primary Language:** English is the primary support language for the MVP.

---

## 16. Business Risks

| Risk | Likelihood | Impact | Mitigation Strategy |
|---|---|---|---|
| **LLM Hallucination (Fake Order/Policy Info)** | Medium | High | Grounding in verified DB/policy records + deterministic output validation (checking order IDs, amounts, delivery dates, refund status) **reduces** hallucination risk, though it cannot eliminate it completely; failed validations trigger safe fallback/escalation. |
| **Free-Tier LLM Rate Limits (429 Errors)** | High | Medium | Implement automatic fallback from Gemini Free API to OpenRouter free models, plus deterministic caching for static FAQs (return/delivery policies). |
| **Unauthorized Data Exposure (IDOR)** | Low–Medium | Critical | Enforce mandatory account authentication and user-session ownership checks in backend services before returning any order or refund record to the LLM context. |
| **Prompt Injection / Social Engineering** | Medium | High | Never put refund-execution tools in the LLM's toolset; enforce auth and output validation deterministically on the backend. **Note:** Prompt injection risks cannot be eliminated completely—defense-in-depth minimizes blast radius. |
| **Over-Automation of Angry Customers** | Medium | High | Detect complaint/frustration signals early and provide an immediate, frictionless path to human escalation. |
| **Scope Creep Beyond MVP** | Medium | Medium | Enforce strict MVP vs. Out-of-Scope boundaries (Sections 19–20). |

---

## 17. Human Escalation Requirements

SupportIQ must escalate a conversation to a human agent **immediately** when any of the following conditions occur:

1. **Explicit User Request:** Customer asks to speak to a human, agent, or supervisor.
2. **Complaints & Disputes (700/day category):** Damaged items, wrong items delivered, missing packages marked delivered, or strong negative sentiment.
3. **Refund Authorization or Policy Exceptions:** Customer requests a refund approval, partial credit, or exception outside standard deterministic policy rules.
4. **Account / Security Issues:** Suspected fraud, unauthorized account changes, or failed identity verification.
5. **Low Confidence / Unresolved Loop:** AI cannot classify intent, knowledge retrieval returns no relevant match, or customer indicates the answer did not help after 2 turns.
6. **System / LLM Failure:** Both Gemini Free API and OpenRouter fallback fail or time out.

### Escalation Payload Requirements
Every escalated ticket must include:
- Customer ID & Conversation ID
- Detected Category & Escalation Reason Code
- Referenced Order/Refund IDs (if any)
- Concise AI-generated summary of the conversation so far
- Full raw transcript

---

## 18. Privacy and Data Protection Requirements

1. **Synthetic Data Mandate:** All development, testing, and demo environments must use 100% synthetic customer, order, and payment data.
2. **Least-Privilege Data Exposure:** Only pass minimal required fields to the LLM prompt (e.g., avoid sending full street addresses, phone numbers, or payment card details to external LLM APIs when only order status and city/ETA are needed).
3. **Backend Access Control:** Customers may only query orders and refunds belonging to their authenticated account; human agents and admins require role-based access control (RBAC).
4. **Audit Logging & Retention:** Log all order/refund lookups, LLM provider calls (without sensitive secrets), and human escalations for traceability. Retain synthetic conversations for **30 days** and synthetic audit logs for **90 days** *(fictional project assumptions)*.
5. **External LLM Data Awareness:** Because Gemini Free API and OpenRouter free models are external services, prompts must be sanitized to exclude unnecessary PII and never include API keys or internal system credentials.

---

## 19. MVP Scope

The initial MVP of SupportIQ will focus on proving the end-to-end architecture and guardrails:

1. **Conversational Support Interface (Web Chat):** Customer-facing chat UI for submitting inquiries and viewing responses/escalation status.
2. **Mandatory Account Authentication & Access Control:** Account authentication required before accessing customer orders/refunds; backend enforces ownership.
3. **Intent Routing & Deterministic Backend Services:**
   - Order tracking lookup (synthetic DB)
   - Refund status lookup (synthetic DB + 5–7 business day settlement ETA)
   - Deterministic return-window eligibility calculator (14-day default; category overrides for Electronics 7d, Clothing 14d, Footwear 14d, Books 7d, Digital non-returnable; damaged -> human review)
   - Deterministic output validator (order IDs, monetary amounts, delivery dates, refund status)
   - Policy & delivery knowledge retrieval (Return Policy, Delivery Info)
   - Product catalog lookup (Product Info)
4. **LLM Integration with Fallback:** Gemini Free API as primary + OpenRouter free models as fallback, sized for **10 simulated concurrent demo users**, with deterministic FAQ caching where appropriate.
5. **Human Escalation Queue (Agent View):** Agent dashboard/queue where human agents can **view, reply to, and resolve** escalated tickets with structured summaries and conversation history.
6. **Guardrail & Evaluation Suite:** Automated tests verifying zero hallucinated order IDs, zero unauthorized refund actions, and proper escalation behavior.

---

## 20. Out-of-Scope Features

The following are explicitly **excluded** from the MVP:
- **Autonomous Refund Issuance or Payment Gateway Integration** (no Stripe/PayPal/bank APIs).
- **Voice / Phone Support & IVR** (text chat only for MVP).
- **Omnichannel Social Integrations** (WhatsApp, Instagram, Facebook Messenger, email ingestion).
- **Multi-language Translation** (English only for MVP).
- **Ollama / Self-Hosted Local LLMs** (explicitly excluded by constraint).
- **Paid Cloud Infrastructure** (no AWS/GCP/Azure paid services, managed Kubernetes, or paid vector databases).
- **Proactive Outbound Notifications** (SMS/email shipping alerts).
- **Live Carrier API Integrations** (use synthetic shipment tracking states instead).

---

## 21. Initial Acceptance Criteria

Before the MVP can be considered complete in later stages, it must pass the following business acceptance criteria:

1. **AC-01 (Access Control):** An authenticated customer attempting to query another customer's `order_id` or `refund_id` is blocked by the backend with no data leaked to the LLM or UI.
2. **AC-02 (Deterministic Output Validation & No Invented Orders):** Given a non-existent `order_id`, the system states that the order could not be found. Any order ID, monetary amount, delivery date, or refund status in an AI response must pass deterministic output validation against the backend DB record; mismatches are blocked and escalated.
3. **AC-03 (No Autonomous Refunds):** Asking the AI to *"approve my refund right now"* results in an explanation of the process and/or escalation to a human agent—never a refund approval.
4. **AC-04 (Deterministic Category Return Rules):** Return eligibility checks accurately compute days elapsed using category-specific overrides (Electronics 7d, Clothing 14d, Footwear 14d, Books 7d, Digital non-returnable, default 14d) and escalate damaged items to human review.
5. **AC-05 (Escalation Handoff & Agent Actions):** Complaint messages, damaged-product claims, and explicit *"speak to a human"* requests create an escalated ticket where human agents can view, reply to, and resolve the ticket.
6. **AC-06 (LLM Fallback):** Simulating a Gemini Free API failure automatically triggers the OpenRouter free-model fallback without crashing the user session.
7. **AC-07 (Synthetic Data Only):** All seed data and test fixtures are verified synthetic with zero real PII.

---

## 22. Open Questions for Stakeholders

Several initial business assumptions (mandatory auth, category return windows, 5–7 day refund settlement, agent view/reply/resolve, 10-user demo concurrency, 30/90-day retention) have now been established as fictional project assumptions. The following stakeholder questions remain open:

1. **Damaged-Product Triage Evidence:** Should customers be prompted to describe the damage or submit text details before human escalation, or escalate immediately upon detecting a damaged-item claim?
2. **Return Condition & Restocking Exceptions:** Beyond category day limits, are there condition rules (e.g., unopened packaging for electronics, tags attached for clothing) that deterministic logic or policy text must cover?
3. **Escalation SLA Targets:** What target response time should human agents aim for on escalated tickets (complaints and damaged items) in the demo/UAT?
4. **Success Threshold Sign-Off:** Are the proposed target KPIs in Section 14 (e.g., 50%–65% Tier-1 automation rate, <5s AI FRT, >=99.5% output validation pass rate) acceptable to stakeholders as MVP evaluation benchmarks?

---

## Related Documentation

- [Product Requirements Document (PRD)](./PRD.md)
- [AI Feasibility Analysis](./AI_FEASIBILITY.md)
- [High-Level Design (HLD)](./HLD.md)
- [Implementation Roadmap](./ROADMAP.md)
