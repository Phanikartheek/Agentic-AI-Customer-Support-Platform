import { FormEvent, useEffect, useState } from "react";
import { AppShell } from "../components/AppShell";
import { apiRequest } from "../lib/api";

interface AnalyticsData {
  total_conversations: number;
  escalated_conversations: number;
  escalation_rate: number | null;
  total_customer_messages: number;
  open_tickets: number;
  resolved_tickets: number;
  feedback_count: number;
  avg_feedback_rating: number | null;
  total_ai_executions: number;
  avg_ai_latency_ms: number | null;
  ai_failure_rate: number | null;
  fallback_rate: number | null;
  total_input_tokens: number;
  total_output_tokens: number;
  providers: { provider: string; count: number; avg_latency_ms: number | null }[];
}

interface KnowledgeDoc {
  id: string;
  title: string;
  doc_type: string;
  version: number;
  chunk_count: number;
  is_active: boolean;
}

interface AdminUser {
  id: string;
  email: string;
  full_name: string;
  role: string;
  is_active: boolean;
}

interface AILogRow {
  id: string;
  prompt_version: string;
  provider: string;
  model_id: string;
  intent: string | null;
  input_tokens: number;
  output_tokens: number;
  latency_ms: number;
  validation_passed: boolean;
  escalated: boolean;
}

export function AdminDashboard() {
  const [analytics, setAnalytics] = useState<AnalyticsData | null>(null);
  const [docs, setDocs] = useState<KnowledgeDoc[]>([]);
  const [users, setUsers] = useState<AdminUser[]>([]);
  const [aiLogs, setAiLogs] = useState<AILogRow[]>([]);
  const [title, setTitle] = useState("");
  const [docType, setDocType] = useState("faq");
  const [content, setContent] = useState("");
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  async function refreshAll() {
    setLoading(true);
    setLoadError(null);
    try {
      const [a, d, u, l] = await Promise.all([
        apiRequest<AnalyticsData>("/api/v1/admin/analytics"),
        apiRequest<{ items: KnowledgeDoc[] }>("/api/v1/knowledge/documents"),
        apiRequest<AdminUser[]>("/api/v1/admin/users"),
        apiRequest<AILogRow[]>("/api/v1/admin/ai-logs"),
      ]);
      setAnalytics(a);
      setDocs(d.items);
      setUsers(u);
      setAiLogs(l);
    } catch (err) {
      setLoadError(err instanceof Error ? err.message : "Failed to load admin console data.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void refreshAll();
  }, []);

  async function handleIngest(e: FormEvent) {
    e.preventDefault();
    setStatusMsg(null);
    setActionError(null);
    try {
      const res = await apiRequest<{ version: number; chunk_count: number }>(
        "/api/v1/knowledge/documents",
        {
          method: "POST",
          body: JSON.stringify({ title, doc_type: docType, content }),
        },
      );
      setStatusMsg(`Ingested v${res.version} (${res.chunk_count} chunks).`);
      setTitle("");
      setContent("");
      await refreshAll();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Failed to ingest knowledge document.");
    }
  }

  async function toggleUser(u: AdminUser) {
    setActionError(null);
    try {
      await apiRequest(`/api/v1/admin/users/${u.id}/status`, {
        method: "PATCH",
        body: JSON.stringify({ is_active: !u.is_active }),
      });
      await refreshAll();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Failed to update user status.");
    }
  }

  return (
    <AppShell title="Admin & Observability Console">
      {loadError && (
        <div
          role="alert"
          className="mb-4 flex items-center justify-between rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800"
        >
          <span>{loadError}</span>
          <button
            type="button"
            onClick={() => void refreshAll()}
            className="rounded border border-red-300 bg-white px-3 py-1 text-xs font-medium text-red-700 hover:bg-red-100"
          >
            Retry
          </button>
        </div>
      )}
      {actionError && (
        <div
          role="alert"
          className="mb-4 rounded-lg border border-red-200 bg-red-50 px-4 py-2.5 text-xs text-red-800"
        >
          {actionError}
        </div>
      )}
      {loading && !analytics && !loadError && (
        <p className="mb-4 text-sm text-slate-500">Loading admin console...</p>
      )}
      {analytics && (
        <div className="mb-6 grid gap-4 sm:grid-cols-4">
          <div className="rounded-lg border border-slate-200 bg-white p-4">
            <div className="text-xs text-slate-500">Conversations / Escalation</div>
            <div className="text-xl font-semibold">
              {analytics.total_conversations} (
              {analytics.escalation_rate !== null
                ? `${(analytics.escalation_rate * 100).toFixed(1)}%`
                : "N/A"}
              )
            </div>
          </div>
          <div className="rounded-lg border border-slate-200 bg-white p-4">
            <div className="text-xs text-slate-500">Tickets (Open / Resolved)</div>
            <div className="text-xl font-semibold">
              {analytics.open_tickets} / {analytics.resolved_tickets}
            </div>
          </div>
          <div className="rounded-lg border border-slate-200 bg-white p-4">
            <div className="text-xs text-slate-500">Avg AI Latency / Executions</div>
            <div className="text-xl font-semibold">
              {analytics.avg_ai_latency_ms ?? 0} ms ({analytics.total_ai_executions})
            </div>
          </div>
          <div className="rounded-lg border border-slate-200 bg-white p-4">
            <div className="text-xs text-slate-500">Feedback Avg Rating</div>
            <div className="text-xl font-semibold">
              {analytics.avg_feedback_rating ?? "N/A"} ({analytics.feedback_count})
            </div>
          </div>
        </div>
      )}

      <div className="mb-6 grid gap-6 lg:grid-cols-2">
        <div className="rounded-lg border border-slate-200 bg-white p-4">
          <h2 className="mb-3 text-base font-semibold">Ingest Knowledge Document</h2>
          <form onSubmit={handleIngest} className="space-y-3">
            <input
              type="text"
              required
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="Document title"
              className="w-full rounded border border-slate-300 px-3 py-1.5 text-sm"
            />
            <select
              value={docType}
              onChange={(e) => setDocType(e.target.value)}
              className="w-full rounded border border-slate-300 px-3 py-1.5 text-sm"
            >
              <option value="return_policy">return_policy</option>
              <option value="refund_policy">refund_policy</option>
              <option value="shipping_info">shipping_info</option>
              <option value="cancellation_policy">cancellation_policy</option>
              <option value="product_info">product_info</option>
              <option value="support_procedure">support_procedure</option>
              <option value="faq">faq</option>
            </select>
            <textarea
              required
              rows={4}
              value={content}
              onChange={(e) => setContent(e.target.value)}
              placeholder="Policy or FAQ content..."
              className="w-full rounded border border-slate-300 px-3 py-1.5 text-sm"
            />
            <button
              type="submit"
              className="rounded bg-indigo-600 px-4 py-2 text-sm font-medium text-white"
            >
              Ingest & Index
            </button>
          </form>
          {statusMsg && <p className="mt-2 text-xs text-emerald-700">{statusMsg}</p>}
        </div>

        <div className="rounded-lg border border-slate-200 bg-white p-4">
          <h2 className="mb-3 text-base font-semibold">Active Knowledge Base ({docs.length})</h2>
          <ul className="max-h-64 divide-y divide-slate-100 overflow-y-auto text-xs">
            {docs.map((d) => (
              <li key={d.id} className="flex items-center justify-between py-2">
                <div>
                  <div className="font-medium">{d.title}</div>
                  <div className="text-slate-500">
                    {d.doc_type} · v{d.version} · {d.chunk_count} chunks
                  </div>
                </div>
              </li>
            ))}
          </ul>
        </div>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <div className="rounded-lg border border-slate-200 bg-white p-4">
          <h2 className="mb-3 text-base font-semibold">Users & Access</h2>
          <ul className="max-h-64 divide-y divide-slate-100 overflow-y-auto text-xs">
            {users.map((u) => (
              <li key={u.id} className="flex items-center justify-between py-2">
                <div>
                  <div className="font-medium">
                    {u.full_name} ({u.role})
                  </div>
                  <div className="text-slate-500">{u.email}</div>
                </div>
                <button
                  type="button"
                  onClick={() => toggleUser(u)}
                  className="rounded border border-slate-300 px-2 py-1 text-xs"
                >
                  {u.is_active ? "Active" : "Inactive"}
                </button>
              </li>
            ))}
          </ul>
        </div>

        <div className="rounded-lg border border-slate-200 bg-white p-4">
          <h2 className="mb-3 text-base font-semibold">Recent AI Execution Logs</h2>
          <ul className="max-h-64 divide-y divide-slate-100 overflow-y-auto text-xs">
            {aiLogs.map((l) => (
              <li key={l.id} className="py-2">
                <div className="font-medium">
                  {l.provider} ({l.model_id}) · {l.intent ?? "none"}
                </div>
                <div className="text-slate-500">
                  {l.prompt_version} · {l.latency_ms} ms · in:{l.input_tokens}/out:
                  {l.output_tokens} · {l.escalated ? "escalated" : "resolved"}
                </div>
              </li>
            ))}
          </ul>
        </div>
      </div>
    </AppShell>
  );
}
