import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import {
  ApiError,
  apiRequest,
  AuthUser,
  clearStoredAuth,
  getStoredToken,
  setStoredAuth,
  setUnauthorizedHandler,
  TokenResponse,
} from "../lib/api";

export type SessionStatus = "initializing" | "authenticated" | "unauthenticated" | "unavailable";

const SESSION_UNAVAILABLE_MSG =
  "SupportIQ is temporarily unable to connect to the server. Your session has been preserved. Please try again.";

interface AuthContextValue {
  user: AuthUser | null;
  status: SessionStatus;
  loading: boolean;
  retrying: boolean;
  sessionError: string | null;
  login: (email: string, password: string) => Promise<AuthUser>;
  register: (fullName: string, email: string, password: string) => Promise<AuthUser>;
  retrySession: () => Promise<void>;
  logout: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  // Never trust cached localStorage user until /auth/me succeeds.
  const [user, setUser] = useState<AuthUser | null>(null);
  const [status, setStatus] = useState<SessionStatus>(() =>
    getStoredToken() ? "initializing" : "unauthenticated",
  );
  const [retrying, setRetrying] = useState(false);
  const [sessionError, setSessionError] = useState<string | null>(null);
  const authEpochRef = useRef(0);
  const verifyingRef = useRef(false);

  const verifySession = useCallback(async (isRetry = false) => {
    const token = getStoredToken();
    if (!token) {
      clearStoredAuth();
      setUser(null);
      setStatus("unauthenticated");
      setSessionError(null);
      return;
    }
    if (verifyingRef.current) return;
    verifyingRef.current = true;
    const epoch = authEpochRef.current;
    if (isRetry) {
      setRetrying(true);
    } else {
      setStatus("initializing");
    }
    try {
      const me = await apiRequest<AuthUser>("/api/v1/auth/me");
      if (authEpochRef.current !== epoch || !getStoredToken()) return;
      setStoredAuth(token, me);
      setUser(me);
      setStatus("authenticated");
      setSessionError(null);
    } catch (err) {
      if (authEpochRef.current !== epoch) return;
      if (err instanceof ApiError && (err.status === 401 || err.status === 403)) {
        clearStoredAuth();
        setUser(null);
        setStatus("unauthenticated");
        setSessionError(null);
      } else {
        // Preserve stored credentials on temporary network or 5xx outages.
        setUser(null);
        setStatus("unavailable");
        setSessionError(SESSION_UNAVAILABLE_MSG);
      }
    } finally {
      verifyingRef.current = false;
      if (authEpochRef.current === epoch) {
        setRetrying(false);
      }
    }
  }, []);

  const logout = useCallback(() => {
    authEpochRef.current += 1;
    verifyingRef.current = false;
    clearStoredAuth();
    setUser(null);
    setStatus("unauthenticated");
    setRetrying(false);
    setSessionError(null);
  }, []);

  useEffect(() => {
    setUnauthorizedHandler(() => {
      authEpochRef.current += 1;
      verifyingRef.current = false;
      setUser(null);
      setStatus("unauthenticated");
      setRetrying(false);
      setSessionError(null);
    });
    return () => setUnauthorizedHandler(null);
  }, []);

  useEffect(() => {
    void verifySession(false);
  }, [verifySession]);

  async function login(email: string, password: string): Promise<AuthUser> {
    authEpochRef.current += 1;
    const data = await apiRequest<TokenResponse>("/api/v1/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    });
    setStoredAuth(data.access_token, data.user);
    setUser(data.user);
    setStatus("authenticated");
    setSessionError(null);
    return data.user;
  }

  async function register(
    fullName: string,
    email: string,
    password: string,
  ): Promise<AuthUser> {
    await apiRequest<AuthUser>("/api/v1/auth/register", {
      method: "POST",
      body: JSON.stringify({ full_name: fullName, email, password }),
    });
    return login(email, password);
  }

  async function retrySession(): Promise<void> {
    await verifySession(true);
  }

  const loading = status === "initializing";

  return (
    <AuthContext.Provider
      value={{
        user,
        status,
        loading,
        retrying,
        sessionError,
        login,
        register,
        retrySession,
        logout,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
