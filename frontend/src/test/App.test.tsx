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
            ai_summary: "[AI-Generated Summary] Damaged item",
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
  });
});
