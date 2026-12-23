import React, { useEffect, useRef } from "react";

declare global {
  interface Window {
    google?: {
      accounts: {
        oauth2: {
          initCodeClient: (config: {
            client_id: string;
            scope: string;
            ux_mode?: string;
            callback: (response: { code?: string; error?: string }) => void;
          }) => { requestCode: () => void };
        };
      };
    };
  }
}

interface Props {
  clientId: string;
  onCode: (code: string) => void;
  onError: (message: string) => void;
}

export function GoogleSignInButton({ clientId, onCode, onError }: Props): React.ReactElement {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const clientRef = useRef<{ requestCode: () => void } | null>(null);

  useEffect(() => {
    const script = document.createElement("script");
    script.src = "https://accounts.google.com/gsi/client";
    script.async = true;
    script.onload = () => {
      if (!window.google) return;
      clientRef.current = window.google.accounts.oauth2.initCodeClient({
        client_id: clientId,
        scope: "openid email profile",
        ux_mode: "popup",
        callback: (response) => {
          if (response.code) onCode(response.code);
          else if (response.error) onError(response.error);
        },
      });
    };
    document.head.appendChild(script);
    return () => {
      document.head.removeChild(script);
    };
  }, [clientId, onCode, onError]);

  return (
    <div ref={containerRef}>
      <button
        type="button"
        className="w-full rounded-card border border-line bg-panel px-4 py-2 text-text hover:border-mint"
        onClick={() => clientRef.current?.requestCode()}
      >
        Sign in with Google
      </button>
    </div>
  );
}