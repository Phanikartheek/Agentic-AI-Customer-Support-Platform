import { FormEvent, useEffect, useState } from "react";
import { AppShell } from "../components/AppShell";
import { apiRequest } from "../lib/api";
import type {
  ChatMessage,
  ConversationSummary,
  OrderDetail,
  OrderSummary,
  RefundDetail,
  ReturnCheckResult,
  TicketDetail,
  TicketSummary,
} from "../lib/types";

const SUGGESTED_QUESTIONS = [
  "What is the return window for electronics?",
  "How long does refund settlement take?",
  "Where is my order?",
  "My product arrived damaged.",
];

export function CustomerDashboard() {
  const [tab, setTab] = useState<"chat" | "orders" | "refunds" | "tickets">("chat");
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [activeConvId, setActiveConvId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [chatInput, setChatInput] = useState("");
  const [sending, setSending] = useState(false);
  const [chatError, setChatError] = useState<string | null>(null);
  const [ratedMessages, setRatedMessages] = useState<Record<string, number>>({});
  const [submittingFeedback, setSubmittingFeedback] = useState<Record<string, boolean>>({});
  const [feedbackError, setFeedbackError] = useState<Record<string, string>>({});

  const [orders, setOrders] = useState<OrderSummary[]>([]);
  const [selectedOrder, setSelectedOrder] = useState<OrderDetail | null>(null);
  const [returnResult, setReturnResult] = useState<ReturnCheckResult | null>(null);
  const [isDamaged, setIsDamaged] = useState(false);

  const [refundQuery, setRefundQuery] = useState("");
  const [refundDetail, setRefundDetail] = useState<RefundDetail | null>(null);
  const [refundError, setRefundError] = useState<string | null>(null);

  const [tickets, setTickets] = useState<TicketSummary[]>([]);
  const [selectedTicket, setSelectedTicket] = useState<TicketDetail | null>(null);
  const [ticketReply, setTicketReply] = useState("");

  async function loadConversations() {
    const res = await apiRequest<{ items: ConversationSummary[] }>("/api/v1/conversations");
    setConversations(res.items);
    if (!activeConvId && res.items.length > 0) {
      setActiveConvId(res.items[0].id);
    }
  }

  useEffect(() => {
    loadConversations().catch(() => {});
    apiRequest<{ items: OrderSummary[] }>("/api/v1/orders?page_size=20")
      .then((d) => setOrders(d.items))
      .catch(() => {});
    apiRequest<{ items: TicketSummary[] }>("/api/v1/tickets?page_size=20")
      .then((d) => setTickets(d.items))
      .catch(() => {});
  }, []);

  useEffect(() => {
    if (!activeConvId) return;
    apiRequest<{ messages: ChatMessage[] }>(`/api/v1/conversations/${activeConvId}`)
      .then((d) => {
        setMessages(d.messages);
        const persistedRatings: Record<string, number> = {};
        for (const m of d.messages) {
          if (m.feedback_rating === 1 || m.feedback_rating === -1) {
            persistedRatings[m.id] = m.feedback_rating;
          }
        }
        setRatedMessages((prev) => ({ ...prev, ...persistedRatings }));
      })
      .catch(() => {});
  }, [activeConvId]);

  async function startNewConversation() {
    const conv = await apiRequest<ConversationSummary>("/api/v1/conversations", {
      method: "POST",
    });
    setConversations((prev) => [conv, ...prev]);
    setActiveConvId(conv.id);
    setMessages([]);
  }

  async function handleSendChat(e: FormEvent) {
    e.preventDefault();
    if (!chatInput.trim()) return;
    setChatError(null);
    setSending(true);
    try {
      let convId = activeConvId;
      if (!convId) {
        const conv = await apiRequest<ConversationSummary>("/api/v1/conversations", {
          method: "POST",
        });
        convId = conv.id;
        setConversations((prev) => [conv, ...prev]);
        setActiveConvId(convId);
      }
      const turn = await apiRequest<{
        user_message: ChatMessage;
        assistant_message: ChatMessage;
        escalated: boolean;
      }>(`/api/v1/conversations/${convId}/messages`, {
        method: "POST",
        body: JSON.stringify({
          content: chatInput.trim(),
          client_message_uuid: crypto.randomUUID(),
        }),
      });
      setMessages((prev) => [...prev, turn.user_message, turn.assistant_message]);
      setChatInput("");
      if (turn.escalated) {
        setConversations((prev) =>
          prev.map((c) => (c.id === convId ? { ...c, status: "escalated" } : c)),
        );
        apiRequest<{ items: TicketSummary[] }>("/api/v1/tickets?page_size=20")
          .then((d) => setTickets(d.items))
          .catch(() => {});
      }
    } catch (err) {
      setChatError(err instanceof Error ? err.message : "Failed to send message.");
    } finally {
      setSending(false);
    }
  }

  async function rateMessage(msgId: string, rating: number) {
    if (submittingFeedback[msgId] || ratedMessages[msgId] !== undefined) return;
    setFeedbackError((prev) => {
      const next = { ...prev };
      delete next[msgId];
      return next;
    });
    setSubmittingFeedback((prev) => ({ ...prev, [msgId]: true }));
    try {
      await apiRequest(`/api/v1/messages/${msgId}/feedback`, {
        method: "POST",
        body: JSON.stringify({ rating }),
      });
      setRatedMessages((prev) => ({ ...prev, [msgId]: rating }));
    } catch (err) {
      setFeedbackError((prev) => ({
        ...prev,
        [msgId]: err instanceof Error ? err.message : "Failed to submit feedback.",
      }));
    } finally {
      setSubmittingFeedback((prev) => ({ ...prev, [msgId]: false }));
    }
  }

  async function inspectOrder(orderNumber: string) {
    setReturnResult(null);
    const detail = await apiRequest<OrderDetail>(`/api/v1/orders/${orderNumber}`);
    setSelectedOrder(detail);
  }

  async function runReturnCheck(orderNumber: string, itemId: string) {
    const res = await apiRequest<ReturnCheckResult>(
      `/api/v1/orders/${orderNumber}/return-check`,
      {
        method: "POST",
        body: JSON.stringify({ order_item_id: itemId, is_damaged: isDamaged }),
      },
    );
    setReturnResult(res);
  }

  async function lookupRefund(e: FormEvent) {
    e.preventDefault();
    setRefundError(null);
    setRefundDetail(null);
    try {
      const data = await apiRequest<RefundDetail>(`/api/v1/refunds/${refundQuery.trim()}`);
      setRefundDetail(data);
    } catch (err) {
      setRefundError(err instanceof Error ? err.message : "Refund not found.");
    }
  }

  async function openTicket(ticketId: string) {
    const detail = await apiRequest<TicketDetail>(`/api/v1/tickets/${ticketId}`);
    setSelectedTicket(detail);
  }

  async function sendTicketReply(e: FormEvent) {
    e.preventDefault();
    if (!selectedTicket || !ticketReply.trim()) return;
    await apiRequest(`/api/v1/tickets/${selectedTicket.ticket_id}/replies`, {
      method: "POST",
      body: JSON.stringify({ content: ticketReply.trim() }),
    });
    setTicketReply("");
    await openTicket(selectedTicket.ticket_id);
  }

  return (
    <AppShell title="Customer Support Portal">
      <div className="mb-6 flex flex-wrap gap-2 border-b border-slate-200 pb-3">
        {(["chat", "orders", "refunds", "tickets"] as const).map((t) => (
          <button
            key={t}
            type="button"
            onClick={() => setTab(t)}
            className={`rounded-md px-3 py-1.5 text-sm font-medium capitalize ${
              tab === t
                ? "bg-indigo-600 text-white"
                : "bg-white text-slate-700 border border-slate-200 hover:bg-slate-100"
            }`}
          >
            {t === "chat" ? "AI Assistant" : t}
          </button>
        ))}
      </div>

      {tab === "chat" && (
        <div className="grid gap-6 lg:grid-cols-4">
          <div className="rounded-lg border border-slate-200 bg-white p-4">
            <button
              type="button"
              onClick={startNewConversation}
              className="mb-3 w-full rounded-md bg-indigo-600 px-3 py-2 text-sm font-medium text-white hover:bg-indigo-700"
            >
              + New Conversation
            </button>
            <div className="space-y-1.5">
              {conversations.length === 0 ? (
                <p className="text-xs text-slate-500">No conversations yet.</p>
              ) : (
                conversations.map((c) => (
                  <button
                    key={c.id}
                    type="button"
                    onClick={() => setActiveConvId(c.id)}
                    className={`w-full rounded px-2.5 py-2 text-left text-xs ${
                      activeConvId === c.id
                        ? "bg-indigo-50 font-medium text-indigo-700"
                        : "hover:bg-slate-100 text-slate-700"
                    }`}
                  >
                    <div className="truncate">{c.id.slice(0, 8)}...</div>
                    <div className="text-[11px] text-slate-500">{c.status}</div>
                  </button>
                ))
              )}
            </div>
          </div>

          <div className="flex flex-col rounded-lg border border-slate-200 bg-white p-4 lg:col-span-3">
            <div className="mb-3 flex flex-wrap gap-2">
              {SUGGESTED_QUESTIONS.map((q) => (
                <button
                  key={q}
                  type="button"
                  onClick={() => setChatInput(q)}
                  className="rounded-full border border-slate-200 bg-slate-50 px-3 py-1 text-xs text-slate-700 hover:bg-slate-100"
                >
                  {q}
                </button>
              ))}
            </div>

            <div className="mb-4 h-96 space-y-3 overflow-y-auto rounded border border-slate-100 bg-slate-50 p-3">
              {messages.length === 0 ? (
                <p className="text-sm text-slate-500">
                  Ask a question about ShopEase policies, orders, returns, or refunds.
                </p>
              ) : (
                messages.map((m) => (
                  <div
                    key={m.id}
                    className={`rounded-lg p-3 text-sm ${
                      m.sender_type === "customer"
                        ? "ml-auto max-w-xl bg-indigo-600 text-white"
                        : "mr-auto max-w-xl border border-slate-200 bg-white text-slate-800"
                    }`}
                  >
                    <p>{m.content}</p>
                    {m.citations && Array.isArray(m.citations) && m.citations.length > 0 && (
                      <div className="mt-2 border-t border-slate-100 pt-1.5 text-xs text-slate-500">
                        Sources:{" "}
                        {m.citations.map((c) => `${c.title} (v${c.version})`).join(", ")}
                      </div>
                    )}
                    {m.sender_type === "assistant" && (() => {
                      const currentRating = ratedMessages[m.id] ?? m.feedback_rating ?? undefined;
                      const isSubmitting = Boolean(submittingFeedback[m.id]);
                      const isLocked = isSubmitting || currentRating !== undefined;
                      return (
                        <div className="mt-2 space-y-1">
                          <div className="flex items-center gap-1.5 text-xs text-slate-500">
                            <span>Helpful?</span>
                            {[
                              { val: 1, label: "Yes (+1)" },
                              { val: -1, label: "No (-1)" },
                            ].map((opt) => (
                              <button
                                key={opt.val}
                                type="button"
                                disabled={isLocked}
                                aria-pressed={currentRating === opt.val}
                                onClick={() => rateMessage(m.id, opt.val)}
                                className={`rounded px-2 py-0.5 disabled:cursor-not-allowed ${
                                  currentRating === opt.val
                                    ? "bg-indigo-100 font-semibold text-indigo-700"
                                    : "hover:bg-slate-100 disabled:opacity-50"
                                }`}
                              >
                                {opt.label}
                              </button>
                            ))}
                            {isSubmitting && (
                              <span className="text-[11px] text-slate-400">Saving...</span>
                            )}
                            {currentRating !== undefined && !isSubmitting && (
                              <span className="text-[11px] font-medium text-emerald-700">
                                Feedback saved ({currentRating === 1 ? "Helpful" : "Not helpful"})
                              </span>
                            )}
                          </div>
                          {feedbackError[m.id] && (
                            <div className="text-[11px] text-red-600" role="alert">
                              {feedbackError[m.id]}
                            </div>
                          )}
                        </div>
                      );
                    })()}
                  </div>
                ))
              )}
            </div>

            {chatError && (
              <div className="mb-2 text-xs text-red-600" role="alert">
                {chatError}
              </div>
            )}

            <form onSubmit={handleSendChat} className="flex gap-2">
              <input
                type="text"
                value={chatInput}
                onChange={(e) => setChatInput(e.target.value)}
                placeholder="Type your message..."
                className="flex-1 rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none"
              />
              <button
                type="submit"
                disabled={sending}
                className="rounded-md bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
              >
                {sending ? "Sending..." : "Send"}
              </button>
            </form>
          </div>
        </div>
      )}

      {tab === "orders" && (
        <div className="grid gap-6 md:grid-cols-2">
          <div className="rounded-lg border border-slate-200 bg-white p-4">
            <h2 className="mb-3 text-base font-semibold">Your Orders</h2>
            {orders.length === 0 ? (
              <p className="text-sm text-slate-500">No orders found.</p>
            ) : (
              <ul className="divide-y divide-slate-100">
                {orders.map((o) => (
                  <li key={o.order_number} className="flex items-center justify-between py-2.5">
                    <div>
                      <div className="text-sm font-medium">{o.order_number}</div>
                      <div className="text-xs text-slate-500">
                        {o.status} · Ordered {o.ordered_at.slice(0, 10)}
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={() => inspectOrder(o.order_number)}
                      className="rounded border border-slate-300 px-2.5 py-1 text-xs hover:bg-slate-100"
                    >
                      Track / Return
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>

          <div className="rounded-lg border border-slate-200 bg-white p-4">
            <h2 className="mb-3 text-base font-semibold">Order Details & Return Check</h2>
            {!selectedOrder ? (
              <p className="text-sm text-slate-500">Select an order to view tracking and items.</p>
            ) : (
              <div className="space-y-3 text-sm">
                <div>
                  <strong>{selectedOrder.order_number}</strong> — {selectedOrder.status}
                </div>
                {selectedOrder.tracking_number && (
                  <div className="text-xs text-slate-600">
                    Carrier: {selectedOrder.carrier} | Tracking: {selectedOrder.tracking_number}
                  </div>
                )}
                <label className="flex items-center gap-2 text-xs text-slate-700">
                  <input
                    type="checkbox"
                    checked={isDamaged}
                    onChange={(e) => setIsDamaged(e.target.checked)}
                  />
                  Item arrived damaged (routes to human review)
                </label>
                <div className="space-y-2">
                  {selectedOrder.items.map((it) => (
                    <div
                      key={it.order_item_id}
                      className="flex items-center justify-between rounded border border-slate-200 p-2"
                    >
                      <div>
                        <div className="font-medium">{it.name}</div>
                        <div className="text-xs text-slate-500">
                          {it.category} · Qty {it.quantity}
                        </div>
                      </div>
                      <button
                        type="button"
                        onClick={() => runReturnCheck(selectedOrder.order_number, it.order_item_id)}
                        className="rounded bg-slate-900 px-2.5 py-1 text-xs text-white"
                      >
                        Check Return
                      </button>
                    </div>
                  ))}
                </div>
                {returnResult && (
                  <div className="rounded border border-indigo-200 bg-indigo-50 p-3 text-xs">
                    <div>
                      Eligible: <strong>{String(returnResult.eligible)}</strong> | Human Review:{" "}
                      <strong>{String(returnResult.requires_human_review)}</strong> (Window:{" "}
                      {returnResult.window_days}d)
                    </div>
                    <div className="mt-1 text-slate-700">{returnResult.reason}</div>
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      )}

      {tab === "refunds" && (
        <div className="max-w-lg rounded-lg border border-slate-200 bg-white p-4">
          <h2 className="mb-3 text-base font-semibold">Check Refund Status</h2>
          <form onSubmit={lookupRefund} className="flex gap-2">
            <input
              type="text"
              value={refundQuery}
              onChange={(e) => setRefundQuery(e.target.value)}
              placeholder="e.g. REF-DEMO-001"
              className="flex-1 rounded-md border border-slate-300 px-3 py-2 text-sm"
            />
            <button
              type="submit"
              className="rounded-md bg-indigo-600 px-4 py-2 text-sm font-medium text-white"
            >
              Check
            </button>
          </form>
          {refundError && <p className="mt-3 text-sm text-red-600">{refundError}</p>}
          {refundDetail && (
            <div className="mt-4 space-y-1 rounded border border-slate-200 bg-slate-50 p-3 text-sm">
              <div>
                <strong>{refundDetail.refund_number}</strong> — {refundDetail.status}
              </div>
              <div>Amount: INR {refundDetail.amount}</div>
              {refundDetail.eta_from && refundDetail.eta_to && (
                <div className="text-xs text-slate-600">
                  Settlement ETA (5–7 business days): {refundDetail.eta_from.slice(0, 10)} to{" "}
                  {refundDetail.eta_to.slice(0, 10)}
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {tab === "tickets" && (
        <div className="grid gap-6 md:grid-cols-2">
          <div className="rounded-lg border border-slate-200 bg-white p-4">
            <h2 className="mb-3 text-base font-semibold">My Support Tickets</h2>
            {tickets.length === 0 ? (
              <p className="text-sm text-slate-500">No support tickets found.</p>
            ) : (
              <ul className="divide-y divide-slate-100">
                {tickets.map((t) => {
                  const isSelected = selectedTicket?.ticket_id === t.ticket_id;
                  return (
                    <li
                      key={t.ticket_id}
                      className={`flex items-center justify-between py-2.5 ${
                        isSelected ? "border-l-4 border-indigo-600 bg-indigo-50/70 px-2" : ""
                      }`}
                    >
                      <div>
                        <div className="text-sm font-medium">{t.ticket_number}</div>
                        <div className="text-xs text-slate-500">
                          {t.status} · {t.priority} · {t.category}
                        </div>
                      </div>
                      <button
                        type="button"
                        onClick={() => openTicket(t.ticket_id)}
                        className={`rounded border px-2.5 py-1 text-xs ${
                          isSelected
                            ? "border-indigo-600 bg-indigo-600 text-white"
                            : "border-slate-300 hover:bg-slate-100"
                        }`}
                      >
                        {isSelected ? "Viewing" : "View"}
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>
          <div className="rounded-lg border border-slate-200 bg-white p-4">
            <h2 className="mb-3 text-base font-semibold">Ticket Conversation</h2>
            {!selectedTicket ? (
              <p className="text-sm text-slate-500">Select a ticket to view updates.</p>
            ) : (
              <div className="space-y-3 text-sm">
                <div className="flex flex-wrap items-center justify-between gap-2 rounded border border-slate-200 bg-slate-50 p-2.5 text-xs text-slate-700">
                  <div>
                    <span className="font-semibold text-slate-900">
                      {selectedTicket.ticket_number}
                    </span>{" "}
                    · {selectedTicket.category} · Priority: {selectedTicket.priority}
                    {selectedTicket.resolved_at && (
                      <span className="ml-2 text-emerald-700">
                        · Resolved {new Date(selectedTicket.resolved_at).toLocaleDateString()}
                      </span>
                    )}
                  </div>
                  <span className="rounded bg-white px-2 py-0.5 font-medium capitalize text-slate-800 ring-1 ring-slate-200">
                    {selectedTicket.status}
                  </span>
                </div>
                <div className="max-h-60 space-y-2 overflow-y-auto">
                  {selectedTicket.replies.length === 0 ? (
                    <p className="rounded border border-dashed border-slate-200 p-3 text-xs text-slate-500">
                      No replies yet. A support agent will respond here.
                    </p>
                  ) : (
                    selectedTicket.replies.map((m) => (
                      <div key={m.id} className="rounded border border-slate-200 p-2 text-xs">
                        <span className="font-semibold uppercase">{m.sender_role}: </span>
                        <span>{m.content}</span>
                      </div>
                    ))
                  )}
                </div>
                {selectedTicket.status === "resolved" ? (
                  <p className="text-xs text-slate-500">
                    This ticket is resolved and closed to new replies.
                  </p>
                ) : (
                  <form onSubmit={sendTicketReply} className="flex gap-2">
                    <input
                      type="text"
                      value={ticketReply}
                      onChange={(e) => setTicketReply(e.target.value)}
                      placeholder="Reply to support team..."
                      className="flex-1 rounded border border-slate-300 px-2.5 py-1.5 text-xs"
                    />
                    <button
                      type="submit"
                      className="rounded bg-indigo-600 px-3 py-1.5 text-xs text-white"
                    >
                      Reply
                    </button>
                  </form>
                )}
              </div>
            )}
          </div>
        </div>
      )}
    </AppShell>
  );
}
