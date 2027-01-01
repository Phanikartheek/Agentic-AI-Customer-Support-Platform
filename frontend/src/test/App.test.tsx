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
});
