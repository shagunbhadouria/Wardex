import React, { useState } from "react";
import { useAuth } from "./AuthContext";
import { GoogleSignInButton } from "./GoogleSignIn";

const CLIENT_ID = import.meta.env.VITE_GOOGLE_CLIENT_ID ?? "";
const ENABLE_TOKEN_LOGIN = import.meta.env.VITE_ENABLE_TOKEN_LOGIN === "true";

export function LoginScreen(): React.ReactElement {
  const { loginWithGoogleCode, loginWithToken } = useAuth();
  const [tokenInput, setTokenInput] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const handleCode = async (code: string) => {
    setBusy(true);
    setError(null);
    try {
      await loginWithGoogleCode(code);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Sign in failed");
    } finally {
      setBusy(false);
    }
  };

  const handlePaste = () => {
    const value = tokenInput.trim();
    if (!value) return;
    loginWithToken(value);
  };

  return (
    <div className="grain min-h-screen bg-ink flex items-center justify-center p-6">
      <div className="w-full max-w-md rounded-card border border-line bg-panel p-6">
        <h1 className="text-2xl font-heading text-text mb-2">WARDEX</h1>
        <p className="text-muted text-sm mb-6">Sign in to the mission control dashboard.</p>
        {CLIENT_ID && (
          <div className="mb-4">
            <GoogleSignInButton
              clientId={CLIENT_ID}
              onCode={handleCode}
              onError={(m) => setError(m)}
            />
          </div>
        )}
        {busy && <p className="text-muted text-sm mb-4">Signing in...</p>}
        {ENABLE_TOKEN_LOGIN && (
          <div className="border-t border-line pt-4">
            <label className="block text-xs text-muted mb-2">Developer: paste access token</label>
            <input
              className="w-full rounded-card border border-line bg-ink px-3 py-2 text-text font-mono text-sm"
              value={tokenInput}
              onChange={(e) => setTokenInput(e.target.value)}
              placeholder="eyJ..."
            />
            <button
              type="button"
              className="mt-3 w-full rounded-card border border-mint text-mint px-4 py-2 hover:bg-mint hover:text-ink"
              onClick={handlePaste}
            >
              Use token
            </button>
          </div>
        )}
        {error && <p className="text-flare text-sm mt-4">{error}</p>}
      </div>
    </div>
  );
}