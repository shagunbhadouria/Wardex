import { ApiError } from "./errors";
import type { ApiEnvelope } from "./types";

const API_BASE = `${import.meta.env.VITE_API_URL ?? "http://localhost:8000"}/api/v1`;

let accessToken: string | null = null;
let refreshToken: string | null = null;
let authFailureHandler: () => void = () => {};
let refreshPromise: Promise<string | null> | null = null;

function persistTokens(access: string | null, refresh: string | null): void {
  accessToken = access;
  refreshToken = refresh;
  if (access) sessionStorage.setItem("wardex.access", access);
  else sessionStorage.removeItem("wardex.access");
  if (refresh) sessionStorage.setItem("wardex.refresh", refresh);
  else sessionStorage.removeItem("wardex.refresh");
}

export function loadTokensFromStorage(): void {
  const a = sessionStorage.getItem("wardex.access");
  const r = sessionStorage.getItem("wardex.refresh");
  accessToken = a;
  refreshToken = r;
}

export function setTokens(access: string | null, refresh: string | null): void {
  persistTokens(access, refresh);
}

export function clearTokens(): void {
  persistTokens(null, null);
}

export function getAccessToken(): string | null {
  return accessToken;
}

export async function revokeSession(): Promise<void> {
  const token = refreshToken;
  try {
    if (!token) return;
    await fetch(`${API_BASE}/auth/refresh`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ refresh_token: token, revoke: true }),
    });
  } catch {
    // Local sign-out still completes when the server cannot be reached.
  } finally {
    clearTokens();
  }
}

export function configureAuthFailure(handler: () => void): void {
  authFailureHandler = handler;
}

async function refreshAccessToken(): Promise<string | null> {
  if (!refreshToken) return null;
  if (refreshPromise) return refreshPromise;
  refreshPromise = (async () => {
    try {
      const res = await fetch(`${API_BASE}/auth/refresh`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ refresh_token: refreshToken }),
      });
      if (!res.ok) {
        clearTokens();
        return null;
      }
      const env = (await res.json()) as ApiEnvelope<{ token: string; refresh_token: string }>;
      if (!env.success || !env.data) {
        clearTokens();
        return null;
      }
      persistTokens(env.data.token, env.data.refresh_token);
      return env.data.token;
    } catch {
      clearTokens();
      return null;
    } finally {
      refreshPromise = null;
    }
  })();
  return refreshPromise;
}

export async function apiRequest<T>(path: string, init: RequestInit = {}): Promise<T> {
  const doFetch = async (token: string | null): Promise<Response> => {
    const headers = new Headers(init.headers);
    if (token) headers.set("Authorization", `Bearer ${token}`);
    if (init.body && !headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json");
    }
    return fetch(`${API_BASE}${path}`, { ...init, headers });
  };

  let response = await doFetch(accessToken);

  if (response.status === 401) {
    const newToken = await refreshAccessToken();
    if (newToken) {
      response = await doFetch(newToken);
    } else {
      authFailureHandler();
      throw new ApiError(401, "UNAUTHORIZED", "Session expired. Please sign in again.");
    }
  }

  let envelope: ApiEnvelope<T> | null = null;
  try {
    envelope = (await response.json()) as ApiEnvelope<T>;
  } catch {
    envelope = null;
  }

  if (!response.ok) {
    if (response.status === 429) {
      throw new ApiError(429, "RATE_LIMIT_EXCEEDED", "Too many requests. Please wait a moment.");
    }
    const code = envelope?.error?.code ?? "HTTP_ERROR";
    const message = envelope?.error?.message ?? response.statusText;
    throw new ApiError(response.status, code, message, envelope?.error?.fields ?? null);
  }

  if (!envelope || !envelope.success || envelope.data === null) {
    const code = envelope?.error?.code ?? "API_ERROR";
    const message = envelope?.error?.message ?? "Request failed";
    throw new ApiError(response.status, code, message, envelope?.error?.fields ?? null);
  }

  return envelope.data;
}