import { Navigate } from "react-router-dom";
import { useAuth } from "../context/AuthContext";
import { UserRole } from "../lib/api";

export function ProtectedRoute({
  allowedRoles,
  children,
}: {
  allowedRoles: UserRole[];
  children: React.ReactNode;
}) {
  const { user, status, retrying, sessionError, retrySession, logout } = useAuth();

  if (status === "initializing") {
    return (
      <div className="flex min-h-screen items-center justify-center text-sm text-slate-500">
        Verifying session...
      </div>
    );
  }
  if (status === "unavailable") {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-50 px-4">
        <div className="w-full max-w-md rounded-lg border border-amber-200 bg-white p-6 shadow-sm">
          <div className="mb-3 flex items-center gap-2">
            <span className="rounded bg-indigo-600 px-2 py-0.5 text-xs font-semibold text-white">
              SupportIQ
            </span>
            <h2 className="text-base font-semibold text-slate-900">
              Connection Temporarily Unavailable
            </h2>
          </div>
          <div
            role="alert"
            className="mb-4 rounded-md border border-amber-200 bg-amber-50 px-3 py-2.5 text-sm text-amber-900"
          >
            {sessionError ||
              "SupportIQ is temporarily unable to connect to the server. Your session has been preserved. Please try again."}
          </div>
          <div className="flex items-center gap-3">
            <button
              type="button"
              disabled={retrying}
              onClick={() => void retrySession()}
              className="rounded-md bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {retrying ? "Retrying..." : "Retry Session"}
            </button>
            <button
              type="button"
              onClick={logout}
              className="rounded-md border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-100"
            >
              Sign Out
            </button>
          </div>
        </div>
      </div>
    );
  }
  if (status === "unauthenticated" || !user) {
    return <Navigate to="/login" replace />;
  }
  if (!allowedRoles.includes(user.role)) {
    const home =
      user.role === "admin" ? "/admin" : user.role === "agent" ? "/agent" : "/customer";
    return <Navigate to={home} replace />;
  }
  return <>{children}</>;
}
