export type UserRole = "customer" | "agent" | "admin";

export interface AuthUser {
  id: string;
  email: string;
  full_name: string;
  role: UserRole;
  is_active: boolean;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  user: AuthUser;
}

const API_BASE = import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000";

export function getStoredToken(): string | null {
  return localStorage.getItem("supportiq_token");
}

export function setStoredAuth(token: string, user: AuthUser): void {
  localStorage.setItem("supportiq_token", token);
  localStorage.setItem("supportiq_user", JSON.stringify(user));
}

export function clearStoredAuth(): void {
  localStorage.removeItem("supportiq_token");
  localStorage.removeItem("supportiq_user");
}

export function getStoredUser(): AuthUser | null {
  const raw = localStorage.getItem("supportiq_user");
  if (!raw) return null;
  try {
    return JSON.parse(raw) as AuthUser;
  } catch {
    return null;
  }
}

export async function apiRequest<T>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const token = getStoredToken();
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(options.headers as Record<string, string> | undefined),
  };
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }
  const res = await fetch(`${API_BASE}${path}`, { ...options, headers });
  if (res.status === 401) {
    clearStoredAuth();
  }
  if (!res.ok) {
    let msg = `Request failed (${res.status})`;
    try {
      const err = await res.json();
      msg = err.detail || err.message || msg;
    } catch {
      // ignore non-json
    }
    throw new Error(msg);
  }
  return (await res.json()) as T;
}
