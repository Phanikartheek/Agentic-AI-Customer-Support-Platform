import { FormEvent, useEffect, useRef, useState } from "react";
import { AppShell } from "../components/AppShell";
import { apiRequest } from "../lib/api";
import type { TicketDetail, TicketSummary } from "../lib/types";

interface SummarySection {
  label: string;
  value: string;
}

const KNOWN_SUMMARY_HEADINGS = [
  "Customer Issue (Claimed)",
  "Verified References",
  "Verified Findings",
  "Escalation Reason",
  "Actions Taken",
  "Recommended Next Action",
];

function parseEscalationSummary(raw?: string): {
  warning: string;
  sections: SummarySection[];
  legacySegments: string[];
} {
  const text = (raw ?? "").trim();
  const warning = "AI-Generated Summary — Verify Against Transcript";
  const cleaned = text
    .replace(/^\[AI-Generated Summary(?:\s*[—-]\s*Verify Transcript)?\]\s*/i, "")
    .trim();

  const sections: SummarySection[] = [];
  for (const line of cleaned.split(/\r?\n/)) {
    const trimmed = line.trim();
    if (!trimmed) continue;
    const matched = KNOWN_SUMMARY_HEADINGS.find((h) => trimmed.startsWith(`${h}:`));
    if (matched) {
      sections.push({
        label: matched,
        value: trimmed.slice(matched.length + 1).trim() || "None",
      });
    } else if (sections.length > 0) {
      sections[sections.length - 1].value += ` ${trimmed}`;
    }
  }

  if (sections.length > 0) {
    return { warning, sections, legacySegments: [] };
  }

  const legacySegments = cleaned
    ? cleaned
        .split(/\s+\|\s+/)
        .map((s) => s.trim())
        .filter(Boolean)
    : ["No internal escalation summary available."];
  return { warning, sections: [], legacySegments };
}

export function AgentDashboard() {
  const [tickets, setTickets] = useState<TicketSummary[]>([]);
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [priorityFilter, setPriorityFilter] = useState<string>("all");
  const [selected, setSelected] = useState<TicketDetail | null>(null);
  const [replyText, setReplyText] = useState("");
  const [resolutionNote, setResolutionNote] = useState("");
  const [submittingAction, setSubmittingAction] = useState<"reply" | "resolve" | null>(null);
  const submittingRef = useRef(false);
  const [error, setError] = useState<string | null>(null);

  async function loadQueue() {
    const res = await apiRequest<{ items: TicketSummary[] }>("/api/v1/tickets?page_size=50");
    setTickets(res.items);
  }

  useEffect(() => {
    loadQueue().catch((err) =>
      setError(err instanceof Error ? err.message : "Failed to load ticket queue."),
    );
  }, []);

  async function openTicket(ticketId: string) {
    setError(null);
    const d = await apiRequest<TicketDetail>(`/api/v1/tickets/${ticketId}`);
    setSelected(d);
  }

  async function handleReply(e: FormEvent) {
    e.preventDefault();
    if (!selected || !replyText.trim() || submittingRef.current) return;
    submittingRef.current = true;
    setSubmittingAction("reply");
    setError(null);
    try {
      await apiRequest(`/api/v1/tickets/${selected.ticket_id}/replies`, {
        method: "POST",
        body: JSON.stringify({ content: replyText.trim() }),
      });
      setReplyText("");
      await openTicket(selected.ticket_id);
      await loadQueue();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to send reply.");
    } finally {
      submittingRef.current = false;
      setSubmittingAction(null);
    }
  }

  async function handleResolve(e: FormEvent) {
    e.preventDefault();
    if (!selected || !resolutionNote.trim() || submittingRef.current) return;
    submittingRef.current = true;
    setSubmittingAction("resolve");
    setError(null);
    try {
      await apiRequest(`/api/v1/tickets/${selected.ticket_id}/resolve`, {
        method: "PATCH",
        body: JSON.stringify({ resolution_note: resolutionNote.trim() }),
      });
      setResolutionNote("");
      await openTicket(selected.ticket_id);
      await loadQueue();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to resolve ticket.");
    } finally {
      submittingRef.current = false;
      setSubmittingAction(null);
    }
  }

  const filtered = tickets.filter(
    (t) =>
      (statusFilter === "all" || t.status === statusFilter) &&
      (priorityFilter === "all" || t.priority === priorityFilter),
  );

  const openCount = tickets.filter((t) => t.status !== "resolved").length;
  const urgentHighCount = tickets.filter(
    (t) => t.status !== "resolved" && (t.priority === "urgent" || t.priority === "high"),
  ).length;

  return (
    <AppShell title="Support Agent Workspace">
      <div className="mb-6 grid gap-4 sm:grid-cols-3">
        <div className="rounded-lg border border-slate-200 bg-white p-4">
          <div className="text-xs text-slate-500">Queue Total</div>
          <div className="text-2xl font-semibold">{tickets.length}</div>
        </div>
        <div className="rounded-lg border border-slate-200 bg-white p-4">
          <div className="text-xs text-slate-500">Active / Unresolved</div>
          <div className="text-2xl font-semibold">{openCount}</div>
        </div>
        <div className="rounded-lg border border-slate-200 bg-white p-4">
          <div className="text-xs text-slate-500">High / Urgent Priority</div>
          <div className="text-2xl font-semibold">{urgentHighCount}</div>
        </div>
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        <div className="rounded-lg border border-slate-200 bg-white p-4">
          <div className="mb-3 flex gap-2">
            <select
              aria-label="Filter status"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="flex-1 rounded border border-slate-300 px-2 py-1 text-xs"
            >
              <option value="all">All Statuses</option>
              <option value="open">Open</option>
              <option value="in_progress">In Progress</option>
              <option value="resolved">Resolved</option>
            </select>
            <select
              aria-label="Filter priority"
              value={priorityFilter}
              onChange={(e) => setPriorityFilter(e.target.value)}
              className="flex-1 rounded border border-slate-300 px-2 py-1 text-xs"
            >
              <option value="all">All Priorities</option>
              <option value="urgent">Urgent</option>
              <option value="high">High</option>
              <option value="medium">Medium</option>
              <option value="low">Low</option>
            </select>
          </div>
          <ul className="max-h-96 divide-y divide-slate-100 overflow-y-auto">
            {filtered.map((t) => (
              <li key={t.ticket_id}>
                <button
                  type="button"
                  onClick={() => openTicket(t.ticket_id)}
                  className={`w-full px-2 py-2.5 text-left text-xs ${
                    selected?.ticket_id === t.ticket_id ? "bg-indigo-50" : "hover:bg-slate-50"
                  }`}
                >
                  <div className="font-medium text-slate-900">{t.ticket_number}</div>
                  <div className="text-slate-500">
                    {t.status} · {t.priority} · {t.category}
                  </div>
                </button>
              </li>
            ))}
          </ul>
        </div>

        <div className="rounded-lg border border-slate-200 bg-white p-4 lg:col-span-2">
          {!selected ? (
            <p className="text-sm text-slate-500">Select a ticket from the queue to inspect.</p>
          ) : (
            <div className="space-y-4">
              <div className="flex items-center justify-between">
                <div>
                  <h2 className="text-base font-semibold">{selected.ticket_number}</h2>
                  <p className="text-xs text-slate-500">
                    Category: {selected.category} · Priority: {selected.priority}
                  </p>
                </div>
                <span className="rounded bg-slate-100 px-2 py-1 text-xs font-medium">
                  {selected.status}
                </span>
              </div>

              <div className="rounded border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
                <div className="mb-2 flex flex-wrap items-center justify-between gap-2 border-b border-amber-200 pb-1.5">
                  <span className="font-semibold uppercase tracking-wide text-amber-900">
                    Internal Escalation Summary (Staff Only)
                  </span>
                  <span className="rounded bg-amber-100 px-2 py-0.5 text-[11px] font-medium text-amber-800">
                    {parseEscalationSummary(selected.ai_summary).warning}
                  </span>
                </div>
                {(() => {
                  const parsed = parseEscalationSummary(selected.ai_summary);
                  if (parsed.sections.length > 0) {
                    return (
                      <div className="space-y-2">
                        {parsed.sections.map((sec) => (
                          <div
                            key={sec.label}
                            className="rounded border border-amber-200/70 bg-white/70 p-2"
                          >
                            <div className="font-semibold text-amber-950">{sec.label}</div>
                            <div className="mt-0.5 text-amber-900">{sec.value}</div>
                          </div>
                        ))}
                      </div>
                    );
                  }
                  return (
                    <div className="space-y-1.5">
                      {parsed.legacySegments.map((seg, idx) => (
                        <p key={idx} className="text-amber-900">
                          {seg}
                        </p>
                      ))}
                    </div>
                  );
                })()}
              </div>

              <div className="max-h-64 space-y-2 overflow-y-auto rounded border border-slate-100 bg-slate-50 p-3">
                {selected.replies.map((m) => (
                  <div key={m.id} className="rounded border border-slate-200 bg-white p-2 text-xs">
                    <span className="font-semibold uppercase">{m.sender_role}: </span>
                    <span>{m.content}</span>
                  </div>
                ))}
              </div>

              {error && (
                <p role="alert" className="text-xs text-red-600">
                  {error}
                </p>
              )}

              {selected.status !== "resolved" && (
                <div className="space-y-3 border-t border-slate-200 pt-3">
                  <form onSubmit={handleReply} className="flex gap-2">
                    <input
                      type="text"
                      value={replyText}
                      disabled={submittingAction !== null}
                      onChange={(e) => setReplyText(e.target.value)}
                      placeholder="Write a customer-visible reply..."
                      className="flex-1 rounded border border-slate-300 px-3 py-1.5 text-sm disabled:bg-slate-100"
                    />
                    <button
                      type="submit"
                      disabled={submittingAction !== null}
                      className="rounded bg-indigo-600 px-3 py-1.5 text-sm font-medium text-white disabled:cursor-not-allowed disabled:opacity-50"
                    >
                      {submittingAction === "reply" ? "Sending..." : "Send Reply"}
                    </button>
                  </form>
                  <p className="text-[11px] text-slate-500">
                    Resolving posts the resolution summary as a customer-visible message and closes
                    the ticket.
                  </p>
                  <form onSubmit={handleResolve} className="flex gap-2">
                    <input
                      type="text"
                      value={resolutionNote}
                      disabled={submittingAction !== null}
                      onChange={(e) => setResolutionNote(e.target.value)}
                      placeholder="Resolution summary (customer-visible)..."
                      className="flex-1 rounded border border-slate-300 px-3 py-1.5 text-sm disabled:bg-slate-100"
                    />
                    <button
                      type="submit"
                      disabled={submittingAction !== null}
                      className="rounded bg-emerald-600 px-3 py-1.5 text-sm font-medium text-white disabled:cursor-not-allowed disabled:opacity-50"
                    >
                      {submittingAction === "resolve" ? "Resolving..." : "Resolve Ticket"}
                    </button>
                  </form>
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </AppShell>
  );
}
