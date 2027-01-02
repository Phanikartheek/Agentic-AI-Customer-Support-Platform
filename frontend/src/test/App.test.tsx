import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../App";
import { AuthProvider } from "../context/AuthContext";

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <AuthProvider>
        <AppRoutes />
      </AuthProvider>
    </MemoryRouter>,
  );
}

describe("SupportIQ Frontend", () => {
  afterEach(() => {
    localStorage.clear();
    vi.restoreAllMocks();
  });

  it("renders login form and validates short password", () => {
    renderAt("/login");
    expect(screen.getByText(/Sign in to ShopEase Support/i)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText(/Email/i), {
      target: { value: "maya@shopease.synthetic" },
    });
    fireEvent.change(screen.getByLabelText(/Password/i), { target: { value: "123" } });
    fireEvent.submit(screen.getByRole("button", { name: /Sign in/i }).closest("form")!);
    expect(
      screen.getByText(/Enter a valid email and a password of at least 8 characters/i),
    ).toBeInTheDocument();
  });

  it("redirects unauthenticated protected routes to /login", () => {
    renderAt("/customer");
    expect(screen.getByText(/Sign in to ShopEase Support/i)).toBeInTheDocument();
  });

  it("renders registration page", () => {
    renderAt("/register");
    expect(screen.getByText(/Create customer account/i)).toBeInTheDocument();
  });

  it("uses ticket_id, replies, order_item_id, and name matching backend schemas", async () => {
    localStorage.setItem("supportiq_token", "fake-jwt");
    localStorage.setItem(
      "supportiq_user",
      JSON.stringify({
        id: "u1",
        email: "maya@shopease.synthetic",
        full_name: "Maya",
        role: "customer",
        is_active: true,
      }),
    );

    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/api/v1/auth/me")) {
        return new Response(
          JSON.stringify({
            id: "u1",
            email: "maya@shopease.synthetic",
            full_name: "Maya",
            role: "customer",
            is_active: true,
          }),
          { status: 200 },
        );
      }
      if (url.includes("/api/v1/conversations")) {
        return new Response(JSON.stringify({ items: [], page: 1, page_size: 20, has_more: false }), {
          status: 200,
        });
      }
      if (url.includes("/api/v1/orders?")) {
        return new Response(
          JSON.stringify({
            items: [
              {
                order_number: "ORD-DEMO-001",
                status: "delivered",
                carrier: "BlueDart",
                tracking_number: "BD123",
                ordered_at: "2026-12-20T00:00:00Z",
                estimated_delivery_at: null,
                delivered_at: "2026-12-22T00:00:00Z",
              },
            ],
            page: 1,
            page_size: 20,
            has_more: false,
          }),
          { status: 200 },
        );
      }
      if (url.endsWith("/api/v1/orders/ORD-DEMO-001")) {
        return new Response(
          JSON.stringify({
            order_number: "ORD-DEMO-001",
            status: "delivered",
            carrier: "BlueDart",
            tracking_number: "BD123",
            ordered_at: "2026-12-20T00:00:00Z",
            estimated_delivery_at: null,
            delivered_at: "2026-12-22T00:00:00Z",
            items: [
              {
                order_item_id: "item-uuid-1",
                name: "Cotton Shirt",
                quantity: 1,
                category: "clothing",
              },
            ],
          }),
          { status: 200 },
        );
      }
      if (url.includes("/api/v1/tickets?")) {
        return new Response(
          JSON.stringify({
            items: [
              {
                ticket_id: "tkt-uuid-1",
                ticket_number: "TKT-DEMO-001",
                category: "complaints",
                status: "open",
                priority: "high",
                created_at: "2026-12-22T00:00:00Z",
                resolved_at: null,
              },
            ],
            page: 1,
            page_size: 20,
            has_more: false,
          }),
          { status: 200 },
        );
      }
      if (url.endsWith("/api/v1/tickets/tkt-uuid-1")) {
        return new Response(
          JSON.stringify({
            ticket_id: "tkt-uuid-1",
            ticket_number: "TKT-DEMO-001",
            category: "complaints",
            status: "open",
            priority: "high",
            created_at: "2026-12-22T00:00:00Z",
            resolved_at: null,
            replies: [
              {
                id: "rep-1",
                content: "We are investigating.",
                sender_role: "agent",
                created_at: "2026-12-22T01:00:00Z",
              },
            ],
          }),
          { status: 200 },
        );
      }
      return new Response("{}", { status: 404 });
    });
    vi.stubGlobal("fetch", fetchMock);

    renderAt("/customer");
    await waitFor(() => expect(screen.getByText("orders")).toBeInTheDocument());

    fireEvent.click(screen.getByText("orders"));
    await waitFor(() => expect(screen.getByText("ORD-DEMO-001")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: /Track \/ Return/i }));
    await waitFor(() => expect(screen.getByText("Cotton Shirt")).toBeInTheDocument());

    fireEvent.click(screen.getByText("tickets"));
    await waitFor(() => expect(screen.getByText("TKT-DEMO-001")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: /^View$/i }));
    await waitFor(() => expect(screen.getByText("We are investigating.")).toBeInTheDocument());
    expect(screen.queryByText(/AI-Generated Summary/i)).not.toBeInTheDocument();
  });

  it("submits feedback once, shows confirmation, disables buttons, and restores persisted rating", async () => {
    localStorage.setItem("supportiq_token", "cust-token");
    let feedbackPostCount = 0;
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/api/v1/auth/me")) {
        return new Response(
          JSON.stringify({
            id: "cust-1",
            email: "maya@shopease.synthetic",
            full_name: "Maya",
            role: "customer",
            is_active: true,
          }),
          { status: 200 },
        );
      }
      if (url.endsWith("/api/v1/conversations")) {
        return new Response(
          JSON.stringify({
            items: [
              {
                id: "conv-1",
                status: "active",
                started_at: "2026-12-22T00:00:00Z",
                last_message_at: "2026-12-22T00:00:00Z",
                expires_at: "2027-01-21T00:00:00Z",
              },
            ],
          }),
          { status: 200 },
        );
      }
      if (url.endsWith("/api/v1/conversations/conv-1")) {
        return new Response(
          JSON.stringify({
            id: "conv-1",
            status: "active",
            started_at: "2026-12-22T00:00:00Z",
            last_message_at: "2026-12-22T00:00:00Z",
            messages: [
              {
                id: "msg-unrated",
                conversation_id: "conv-1",
                sender_type: "assistant",
                content: "Default return window is 14 days.",
                feedback_rating: null,
                created_at: "2026-12-22T00:00:00Z",
              },
              {
                id: "msg-persisted",
                conversation_id: "conv-1",
                sender_type: "assistant",
                content: "Electronics return window is 7 days.",
                feedback_rating: -1,
                created_at: "2026-12-22T00:01:00Z",
              },
            ],
          }),
          { status: 200 },
        );
      }
      if (url.endsWith("/api/v1/messages/msg-unrated/feedback") && init?.method === "POST") {
        feedbackPostCount += 1;
        return new Response(
          JSON.stringify({
            id: "fb-1",
            message_id: "msg-unrated",
            rating: 1,
            comment: null,
            created_at: "2026-12-22T00:02:00Z",
          }),
          { status: 201 },
        );
      }
      if (url.includes("/api/v1/orders") || url.includes("/api/v1/tickets")) {
        return new Response(JSON.stringify({ items: [] }), { status: 200 });
      }
      return new Response("{}", { status: 404 });
    });
    vi.stubGlobal("fetch", fetchMock);

    renderAt("/customer");

    // Pre-existing persisted -1 rating renders locked and confirmed on load
    await waitFor(() =>
      expect(screen.getByText("Feedback saved (Not helpful)")).toBeInTheDocument(),
    );
    const yesButtons = screen.getAllByRole("button", { name: "Yes (+1)" });
    const noButtons = screen.getAllByRole("button", { name: "No (-1)" });
    expect(yesButtons[1]).toBeDisabled();
    expect(noButtons[1]).toBeDisabled();
    expect(noButtons[1]).toHaveAttribute("aria-pressed", "true");

    // Submit +1 on the unrated message
    fireEvent.click(yesButtons[0]);
    await waitFor(() => expect(screen.getByText("Feedback saved (Helpful)")).toBeInTheDocument());
    expect(yesButtons[0]).toBeDisabled();
    expect(noButtons[0]).toBeDisabled();
    expect(yesButtons[0]).toHaveAttribute("aria-pressed", "true");
    expect(feedbackPostCount).toBe(1);

    // Clicking again does not trigger a duplicate POST
    fireEvent.click(yesButtons[0]);
    expect(feedbackPostCount).toBe(1);
  });

  it("renders resolved customer ticket empty state without reply box and formats agent structured summary", async () => {
    localStorage.setItem("supportiq_token", "cust-token");
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/api/v1/auth/me")) {
        return new Response(
          JSON.stringify({
            id: "u-1",
            email: "maya.demo@supportiq.example",
            full_name: "Maya",
            role: "customer",
            is_active: true,
          }),
          { status: 200 },
        );
      }
      if (url.includes("/api/v1/conversations")) {
        return new Response(JSON.stringify({ items: [] }), { status: 200 });
      }
      if (url.includes("/api/v1/orders")) {
        return new Response(JSON.stringify({ items: [] }), { status: 200 });
      }
      if (url.includes("/api/v1/tickets?")) {
        return new Response(
          JSON.stringify({
            items: [
              {
                ticket_id: "tkt-res-1",
                ticket_number: "TKT-RES-001",
                category: "complaints",
                status: "resolved",
                priority: "normal",
                created_at: "2026-12-22T00:00:00Z",
                resolved_at: "2026-12-23T00:00:00Z",
              },
            ],
          }),
          { status: 200 },
        );
      }
      if (url.endsWith("/api/v1/tickets/tkt-res-1")) {
        return new Response(
          JSON.stringify({
            ticket_id: "tkt-res-1",
            ticket_number: "TKT-RES-001",
            category: "complaints",
            status: "resolved",
            priority: "normal",
            created_at: "2026-12-22T00:00:00Z",
            resolved_at: "2026-12-23T00:00:00Z",
            replies: [],
          }),
          { status: 200 },
        );
      }
      return new Response("{}", { status: 404 });
    });
    vi.stubGlobal("fetch", fetchMock);

    renderAt("/customer");
    await waitFor(() => expect(screen.getByText("tickets")).toBeInTheDocument());
    fireEvent.click(screen.getByText("tickets"));
    await waitFor(() => expect(screen.getByText("TKT-RES-001")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: /^View$/i }));
    await waitFor(() =>
      expect(screen.getByText("No replies yet. A support agent will respond here.")).toBeInTheDocument(),
    );
    expect(screen.getByRole("button", { name: /^Viewing$/i })).toBeInTheDocument();
    expect(screen.getByText("This ticket is resolved and closed to new replies.")).toBeInTheDocument();
    expect(screen.queryByPlaceholderText("Reply to support team...")).not.toBeInTheDocument();

    // Verify AgentDashboard renders structured summary headings and staff-only warning
    localStorage.setItem("supportiq_token", "agent-token");
    const agentFetch = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/api/v1/auth/me")) {
        return new Response(
          JSON.stringify({
            id: "a-1",
            email: "priya.agent@supportiq.example",
            full_name: "Priya",
            role: "agent",
            is_active: true,
          }),
          { status: 200 },
        );
      }
      if (url.includes("/api/v1/tickets?")) {
        return new Response(
          JSON.stringify({
            items: [
              {
                ticket_id: "tkt-ag-1",
                ticket_number: "TKT-AG-001",
                category: "complaints",
                status: "open",
                priority: "high",
                created_at: "2026-12-22T00:00:00Z",
                resolved_at: null,
              },
            ],
          }),
          { status: 200 },
        );
      }
      if (url.endsWith("/api/v1/tickets/tkt-ag-1")) {
        return new Response(
          JSON.stringify({
            ticket_id: "tkt-ag-1",
            ticket_number: "TKT-AG-001",
            category: "complaints",
            status: "open",
            priority: "high",
            created_at: "2026-12-22T00:00:00Z",
            resolved_at: null,
            ai_summary: [
              "[AI-Generated Summary — Verify Transcript]",
              "Customer Issue (Claimed): Headphones arrived cracked.",
              "Verified References: ORD-DEMO-002",
              "Verified Findings: Order ORD-DEMO-002 confirmed delivered.",
              "Escalation Reason: Damaged product report.",
              "Actions Taken: Escalated conversation to human support; ticket created.",
              "Recommended Next Action: Verify photo and arrange replacement.",
            ].join("\n"),
            replies: [],
          }),
          { status: 200 },
        );
      }
      return new Response("{}", { status: 404 });
    });
    vi.stubGlobal("fetch", agentFetch);

    renderAt("/agent");
    await waitFor(() => expect(screen.getByText("TKT-AG-001")).toBeInTheDocument());
    fireEvent.click(screen.getByText("TKT-AG-001"));
    await waitFor(() =>
      expect(screen.getByText("Internal Escalation Summary (Staff Only)")).toBeInTheDocument(),
    );
    expect(
      screen.getByText("AI-Generated Summary — Verify Against Transcript"),
    ).toBeInTheDocument();
    expect(screen.getByText("Customer Issue (Claimed)")).toBeInTheDocument();
    expect(screen.getByText("Headphones arrived cracked.")).toBeInTheDocument();
    expect(screen.getByText("Recommended Next Action")).toBeInTheDocument();
  });

  it("handles AdminDashboard loading, API failure/retry, and AgentDashboard duplicate submission guard", async () => {
    localStorage.setItem("supportiq_token", "admin-token");
    let adminFail = true;
    const adminFetch = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/api/v1/auth/me")) {
        return new Response(
          JSON.stringify({
            id: "adm-1",
            email: "marcus.admin@shopease.synthetic",
            full_name: "Marcus",
            role: "admin",
            is_active: true,
          }),
          { status: 200 },
        );
      }
      if (adminFail) {
        return new Response(JSON.stringify({ error: { message: "Analytics unavailable" } }), {
          status: 503,
        });
      }
      if (url.endsWith("/api/v1/admin/analytics")) {
        return new Response(
          JSON.stringify({
            total_conversations: 12,
            escalated_conversations: 3,
            escalation_rate: 0.25,
            total_customer_messages: 30,
            open_tickets: 2,
            resolved_tickets: 1,
            feedback_count: 5,
            avg_feedback_rating: 0.8,
            total_ai_executions: 20,
            avg_ai_latency_ms: 410,
            ai_failure_rate: 0.0,
            fallback_rate: 0.05,
            total_input_tokens: 1000,
            total_output_tokens: 200,
            providers: [{ provider: "gemini", count: 19, avg_latency_ms: 380 }],
          }),
          { status: 200 },
        );
      }
      if (url.endsWith("/api/v1/knowledge/documents")) {
        return new Response(JSON.stringify({ items: [] }), { status: 200 });
      }
      if (url.endsWith("/api/v1/admin/users")) {
        return new Response(JSON.stringify([]), { status: 200 });
      }
      if (url.endsWith("/api/v1/admin/ai-logs")) {
        return new Response(JSON.stringify([]), { status: 200 });
      }
      return new Response("{}", { status: 404 });
    });
    vi.stubGlobal("fetch", adminFetch);

    renderAt("/admin");
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("Analytics unavailable"));
    adminFail = false;
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    await waitFor(() => expect(screen.getByText("12 (25.0%)")).toBeInTheDocument());

    // AgentDashboard duplicate submission guard and failure recovery
    localStorage.setItem("supportiq_token", "agent-token");
    let replyPosts = 0;
    let resolveReply!: (resp: Response) => void;
    const agentFetch = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/api/v1/auth/me")) {
        return new Response(
          JSON.stringify({
            id: "a-1",
            email: "priya.agent@shopease.synthetic",
            full_name: "Priya",
            role: "agent",
            is_active: true,
          }),
          { status: 200 },
        );
      }
      if (url.includes("/api/v1/tickets?")) {
        return new Response(
          JSON.stringify({
            items: [
              {
                ticket_id: "tkt-dup-1",
                ticket_number: "TKT-DUP-001",
                category: "other",
                status: "open",
                priority: "high",
                created_at: "2026-12-22T00:00:00Z",
                resolved_at: null,
              },
            ],
          }),
          { status: 200 },
        );
      }
      if (url.endsWith("/api/v1/tickets/tkt-dup-1")) {
        return new Response(
          JSON.stringify({
            ticket_id: "tkt-dup-1",
            ticket_number: "TKT-DUP-001",
            category: "other",
            status: "open",
            priority: "high",
            created_at: "2026-12-22T00:00:00Z",
            resolved_at: null,
            ai_summary: "[AI-Generated Summary — Verify Transcript]\nEscalation Reason: Test",
            replies: [],
          }),
          { status: 200 },
        );
      }
      if (url.endsWith("/api/v1/tickets/tkt-dup-1/replies") && init?.method === "POST") {
        replyPosts += 1;
        return await new Promise<Response>((res) => {
          resolveReply = res;
        });
      }
      return new Response("{}", { status: 404 });
    });
    vi.stubGlobal("fetch", agentFetch);

    renderAt("/agent");
    await waitFor(() => expect(screen.getByText("TKT-DUP-001")).toBeInTheDocument());
    fireEvent.click(screen.getByText("TKT-DUP-001"));
    await waitFor(() =>
      expect(screen.getByPlaceholderText("Write a customer-visible reply...")).toBeInTheDocument(),
    );

    const replyInput = screen.getByPlaceholderText("Write a customer-visible reply...");
    fireEvent.change(replyInput, { target: { value: "Investigating now." } });
    const sendBtn = screen.getByRole("button", { name: "Send Reply" });
    fireEvent.click(sendBtn);
    fireEvent.click(sendBtn);
    expect(replyPosts).toBe(1);
    expect(screen.getByRole("button", { name: "Sending..." })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Resolve Ticket" })).toBeDisabled();

    // Simulate failure -> controls re-enable and error alert is shown
    resolveReply(
      new Response(JSON.stringify({ error: { message: "Reply conflict" } }), { status: 409 }),
    );
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("Reply conflict"));
    expect(screen.getByRole("button", { name: "Send Reply" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Resolve Ticket" })).toBeEnabled();
  });

  it("preserves session on network/5xx outage, recovers on Retry Session, blocks cached role spoofing, and ignores stale retry after logout", async () => {
    // 1. Tampered cached user role cannot mount AdminDashboard before /auth/me resolves
    localStorage.setItem("supportiq_token", "cust-token");
    localStorage.setItem(
      "supportiq_user",
      JSON.stringify({
        id: "u-1",
        email: "maya@shopease.synthetic",
        full_name: "Maya",
        role: "admin",
        is_active: true,
      }),
    );

    let mode: "network_err" | "503" | "401" | "ok_customer" | "ok_admin" | "slow_retry" =
      "network_err";
    let authMeCalls = 0;
    let resolveSlowMe!: (r: Response) => void;

    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/api/v1/auth/me")) {
        authMeCalls += 1;
        if (mode === "network_err") throw new TypeError("Failed to fetch");
        if (mode === "503") return new Response("{}", { status: 503 });
        if (mode === "401") return new Response("{}", { status: 401 });
        if (mode === "slow_retry") {
          return await new Promise<Response>((res) => {
            resolveSlowMe = res;
          });
        }
        return new Response(
          JSON.stringify({
            id: "u-1",
            email: "user@shopease.synthetic",
            full_name: mode === "ok_admin" ? "Marcus" : "Maya",
            role: mode === "ok_admin" ? "admin" : "customer",
            is_active: true,
          }),
          { status: 200 },
        );
      }
      if (url.includes("/api/v1/admin/")) {
        return new Response("{}", { status: 403 });
      }
      if (url.includes("/api/v1/conversations") || url.includes("/api/v1/orders") || url.includes("/api/v1/tickets")) {
        return new Response(JSON.stringify({ items: [] }), { status: 200 });
      }
      return new Response("{}", { status: 404 });
    });
    vi.stubGlobal("fetch", fetchMock);

    // Network failure on /admin preserves token and shows outage screen (AdminDashboard never mounts)
    renderAt("/admin");
    await waitFor(() =>
      expect(screen.getByRole("alert")).toHaveTextContent(
        "SupportIQ is temporarily unable to connect to the server. Your session has been preserved. Please try again.",
      ),
    );
    expect(localStorage.getItem("supportiq_token")).toBe("cust-token");
    expect(screen.queryByText("Admin & Observability Console")).not.toBeInTheDocument();

    // HTTP 503 on Retry Session also preserves token; rapid double-click triggers only 1 request
    mode = "503";
    const callsBeforeRetry = authMeCalls;
    const retryBtn = screen.getByRole("button", { name: "Retry Session" });
    fireEvent.click(retryBtn);
    fireEvent.click(retryBtn);
    expect(authMeCalls - callsBeforeRetry).toBe(1);
    await waitFor(() => expect(screen.getByRole("button", { name: "Retry Session" })).toBeEnabled());
    expect(localStorage.getItem("supportiq_token")).toBe("cust-token");

    // Recovery returns verified customer role -> redirects tampered admin path to /customer
    mode = "ok_customer";
    fireEvent.click(screen.getByRole("button", { name: "Retry Session" }));
    await waitFor(() => expect(screen.getByText("Customer Support Portal")).toBeInTheDocument());

    // Logout during in-flight Retry Session ignores stale response
    mode = "slow_retry";
    localStorage.setItem("supportiq_token", "admin-token");
    renderAt("/admin");
    // Initial mount hits slow_retry; click Sign Out? Wait: during initializing, let's test unavailable -> slow_retry -> Sign Out
    resolveSlowMe(new Response("{}", { status: 500 }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Retry Session" })).toBeEnabled());
    mode = "slow_retry";
    fireEvent.click(screen.getByRole("button", { name: "Retry Session" }));
    fireEvent.click(screen.getByRole("button", { name: "Sign Out" }));
    await waitFor(() => expect(screen.getByText("Sign in to ShopEase Support")).toBeInTheDocument());
    resolveSlowMe(
      new Response(
        JSON.stringify({
          id: "adm-1",
          email: "marcus@shopease.synthetic",
          full_name: "Marcus",
          role: "admin",
          is_active: true,
        }),
        { status: 200 },
      ),
    );
    await waitFor(() => expect(screen.getByText("Sign in to ShopEase Support")).toBeInTheDocument());
    expect(localStorage.getItem("supportiq_token")).toBeNull();

    // Expired token (401) clears credentials and redirects to /login
    mode = "401";
    localStorage.setItem("supportiq_token", "expired-jwt");
    renderAt("/admin");
    await waitFor(() => expect(screen.getByText("Sign in to ShopEase Support")).toBeInTheDocument());
    expect(localStorage.getItem("supportiq_token")).toBeNull();

    // Ordinary 403 on an endpoint does NOT log out authenticated admin
    mode = "ok_admin";
    localStorage.setItem("supportiq_token", "valid-admin-jwt");
    renderAt("/admin");
    await waitFor(() => expect(screen.getByText("Admin & Observability Console")).toBeInTheDocument());
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("Request failed (403)"));
    expect(localStorage.getItem("supportiq_token")).toBe("valid-admin-jwt");
  });
});
