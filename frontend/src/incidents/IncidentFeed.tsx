import React from "react";
import { LoadingState, EmptyState, ErrorState } from "../shared/ui/States";
import type { Service } from "../services/types";
import type { Incident } from "./types";

interface Props {
  incidents: Incident[];
  services: Service[];
  loading: boolean;
  error: string | null;
  selectedId: string | null;
  onSelect: (id: string) => void;
  onRetry: () => void;
}

function shortRootCause(rootCause: string | null): string {
  if (!rootCause) return "Root cause not established";
  const flattened = rootCause.replace(/\s+/g, " ").trim();
  return flattened.length > 120 ? `${flattened.slice(0, 117)}...` : flattened;
}

export function IncidentFeed({ incidents, services, loading, error, selectedId, onSelect, onRetry }: Props): React.ReactElement {
  const serviceNames = new Map(services.map((svc) => [svc.id, svc.name]));
  if (loading) return <LoadingState label="Loading incidents" />;
  if (error) return <ErrorState message={error} onRetry={onRetry} />;
  if (incidents.length === 0) return <EmptyState title="No incidents" hint="All systems calm" />;

  return (
    <div className="flex flex-col gap-2 overflow-y-auto">
      {incidents.map((inc) => (
        <button
          key={inc.id}
          type="button"
          onClick={() => onSelect(inc.id)}
          className={`text-left rounded-card border p-2 transition ${
            selectedId === inc.id ? "border-cyan bg-panel" : "border-line bg-panel/60 hover:border-muted"
          }`}
        >
          <div className="flex items-center justify-between gap-2">
            <span className="font-mono text-xs text-text truncate">
              {serviceNames.get(inc.service_id) ?? inc.service_id.slice(0, 8)}
            </span>
            <span className="text-[10px] text-muted whitespace-nowrap">
              {new Date(inc.detected_at).toLocaleString()}
            </span>
          </div>
          <div className="flex items-center justify-between mt-1">
            <span className="text-[10px] text-muted">{inc.severity}</span>
            <span className="text-[10px] text-muted">{inc.status}</span>
          </div>
          <p className="text-xs text-text mt-1 break-words" title={inc.root_cause ?? undefined}>
            {shortRootCause(inc.root_cause)}
          </p>
        </button>
      ))}
    </div>
  );
}