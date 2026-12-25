import React, { useEffect, useState } from "react";
import { apiRequest } from "../shared/api/client";
import { ApiError } from "../shared/api/errors";

interface Props {
  services: { id: string; name: string }[];
  selectedServiceId: string | null;
  incidentPanelOpen?: boolean;
}

const SCENARIOS = [
  { id: "high-error-rate", label: "High error rate" },
  { id: "memory-leak", label: "Memory leak" },
];

export function ChaosMenu({ services, selectedServiceId, incidentPanelOpen = false }: Props): React.ReactElement {
  const [open, setOpen] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (incidentPanelOpen) setOpen(false);
  }, [incidentPanelOpen]);

  const inject = async (scenario: string) => {
    setOpen(false);
    const serviceId = selectedServiceId ?? services[0]?.id;
    if (!serviceId) {
      setMessage("No service selected");
      return;
    }
    setBusy(true);
    setMessage(null);
    try {
      await apiRequest("/chaos/inject", {
        method: "POST",
        body: JSON.stringify({ scenario, service_id: serviceId, duration_seconds: 60 }),
      });
      setMessage(`${scenario} started`);
    } catch (e) {
      if (e instanceof ApiError && e.status === 403) {
        setMessage("admin only");
      } else {
        setMessage(e instanceof Error ? e.message : "Failed");
      }
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="relative">
      <button
        type="button"
        className="rounded-card border border-amber text-amber px-3 py-1 text-xs hover:bg-amber hover:text-ink"
        onClick={() => setOpen((v) => !v)}
      >
        Chaos
      </button>
      {open && (
        <div className="absolute right-0 mt-2 w-48 rounded-card border border-line bg-panel p-2 z-50">
          {SCENARIOS.map((s) => (
            <button
              key={s.id}
              type="button"
              disabled={busy}
              className="block w-full text-left px-2 py-1 text-xs text-text hover:bg-ink rounded"
              onClick={() => void inject(s.id)}
            >
              {s.label}
            </button>
          ))}
          {message && <p className="text-[10px] text-muted mt-2">{message}</p>}
        </div>
      )}
    </div>
  );
}
