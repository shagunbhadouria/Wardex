import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { apiRequest } from "../shared/api/client";
import { setTokens, loadTokensFromStorage, configureAuthFailure, revokeSession } from "../shared/api/client";
import { loadUser, saveUser, decodeJwtPayload } from "./auth";
import type { User, TokenResponse } from "./types";

interface AuthContextValue {
  user: User | null;
  isAuthenticated: boolean;
  loginWithGoogleCode: (code: string) => Promise<void>;
  loginWithToken: (token: string) => void;
  logout: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }): React.ReactElement {
  const [user, setUser] = useState<User | null>(() => loadUser());

  useEffect(() => {
    loadTokensFromStorage();
  }, []);

  const loginWithGoogleCode = useCallback(async (code: string) => {
    const data = await apiRequest<TokenResponse>("/auth/google", {
      method: "POST",
      body: JSON.stringify({ code }),
    });
    setTokens(data.token, data.refresh_token);
    const u = data.user ?? {
      id: decodeJwtPayload(data.token).sub?.toString() ?? "user",
      email: "user",
      role: (decodeJwtPayload(data.token).role as string) ?? "engineer",
    };
    setUser(u);
    saveUser(u);
  }, []);

  const loginWithToken = useCallback((token: string) => {
    const payload = decodeJwtPayload(token);
    setTokens(token, null);
    const u: User = {
      id: (payload.sub as string) ?? "developer",
      email: (payload.email as string) ?? "developer",
      role: (payload.role as string) ?? "engineer",
    };
    setUser(u);
    saveUser(u);
  }, []);

  const logout = useCallback(() => {
    void revokeSession();
    saveUser(null);
    setUser(null);
  }, []);

  useEffect(() => {
    configureAuthFailure(logout);
  }, [logout]);

  const value: AuthContextValue = {
    user,
    isAuthenticated: user !== null && (sessionStorage.getItem("wardex.access") !== null),
    loginWithGoogleCode,
    loginWithToken,
    logout,
  };

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within AuthProvider");
  return ctx;
}