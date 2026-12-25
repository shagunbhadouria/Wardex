import React from "react";
import { useAuth } from "./auth/AuthContext";
import { ChaosMenu } from "./chaos/ChaosMenu";

interface Props {
  wsStatus: "live" | "reconnecting" | "offline";
  services: { id: string; name: string }[];
  selectedServiceId: string | null;
  incidentPanelOpen?: boolean;
}

export function TopBar({ wsStatus, services, selectedServiceId, incidentPanelOpen = false }: Props): React.ReactElement {
  const { user, logout } = useAuth();

  return (
    <header className="flex items-center justify-between px-4 py-3 border-b border-line bg-panel">
      <div className="flex items-center gap-3">
        <h1 className="text-xl font-heading text-text">WARDEX</h1>
        <span
          className={`rounded-full px-2 py-1 text-xs ${
            wsStatus === "live"
              ? "bg-mint/20 text-mint"
              : wsStatus === "reconnecting"
                ? "bg-amber/20 text-amber"
                : "bg-flare/20 text-flare"
          }`}
        >
          {wsStatus}
        </span>
      </div>

      <div className="flex items-center gap-3">
        {user && <span className="text-xs text-muted">{user.email}</span>}
        <button
          type="button"
          className="rounded-card border border-flare text-flare px-2 py-1 text-xs hover:bg-flare hover:text-ink"
          onClick={logout}
        >
          Sign out
        </button>
        <ChaosMenu services={services} selectedServiceId={selectedServiceId} incidentPanelOpen={incidentPanelOpen} />
      </div>
    </header>
  );
}