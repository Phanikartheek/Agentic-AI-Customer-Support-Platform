import { useNavigate } from "react-router-dom";
import { useAuth } from "../context/AuthContext";

export function AppShell({
  title,
  children,
}: {
  title: string;
  children: React.ReactNode;
}) {
  const { user, logout } = useAuth();
  const navigate = useNavigate();

  function handleLogout() {
    logout();
    navigate("/login");
  }

  return (
    <div className="min-h-screen bg-slate-50">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-7xl items-center justify-between px-4 py-3 sm:px-6">
          <div className="flex items-center gap-3">
            <span className="rounded bg-indigo-600 px-2 py-1 text-xs font-semibold text-white">
              SupportIQ
            </span>
            <h1 className="text-base font-semibold text-slate-900">{title}</h1>
          </div>
          {user && (
            <div className="flex items-center gap-4 text-sm">
              <span className="hidden text-slate-600 sm:inline">
                {user.full_name} ({user.role})
              </span>
              <button
                type="button"
                onClick={handleLogout}
                className="rounded-md border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100"
              >
                Sign out
              </button>
            </div>
          )}
        </div>
      </header>
      <main className="mx-auto max-w-7xl px-4 py-6 sm:px-6">{children}</main>
    </div>
  );
}
