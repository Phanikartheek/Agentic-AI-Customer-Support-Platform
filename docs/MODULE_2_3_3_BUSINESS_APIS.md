# Module 2.3.3 Phase B

Use the bearer token from login. All paths below use /api/v1. Lists accept page (default 1)
and page_size (1–100, default 20) and return items and has_more. The eight routes share a
60-request rolling minute per authenticated user per application instance.

## Customer workflow

1. GET /orders and GET /orders/{order_number} return only the customer's purchases.
   Choose an order_item_id UUID from the detail response.
2. POST /orders/{order_number}/return-check accepts order_item_id and a boolean is_damaged.
   The item must belong to that order. Category at purchase sets the inclusive UTC calendar
   deadline. Electronics and books get 7 days, others 14. Digital or non-returnable items
   have no window. Damage always requires human review. A review flag takes precedence
   over eligible=false, which means no automatic approval. This check creates no return.
3. GET /refunds/{refund_number} returns the recorded settlement date and a Monday–Friday
   estimate of 5–7 business days after approval for approved or processing refunds.
   Public holidays are not modeled.

## Ticket workflow

GET /tickets and GET /tickets/{id} restrict customers to their own tickets. Agents and
admins see the queue. Use ticket_id (UUID) from the list. POST /tickets/{id}/replies
accepts content. PATCH /tickets/{id}/resolve requires staff and accepts resolution_note.
Both fields accept 1–4000 characters after trimming. The resolution note becomes a
customer-visible reply. Do not include internal notes. Both writes lock the ticket
and return 409 if it is no longer open or in progress.

## Verification

From the repository root with test dependencies installed and both DATABASE_URL and TEST_DATABASE_ADMIN_URL
pointing at a disposable PostgreSQL 16 instance with pgvector available, run
`python -m pytest backend/tests -q`. The database fixtures create and drop test databases.
