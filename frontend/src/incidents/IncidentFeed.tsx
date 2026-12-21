import React from "react";
import { LoadingState, EmptyState, ErrorState } from "../shared/ui/States";
import type { Incident } from "./types";

interface Props {
  incidents: Incident[];
  loading: boolean;
  error: string | null;
  selectedId: string | null;
  onSelect: (id: string) => void;
  onRetry: () => void;
}

export function IncidentFeed({ incidents, loading, error, selectedId, onSelect, onRetry }: Props): React.ReactElement {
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
          <div className="flex items-center justify-between">
            <span className="font-mono text-xs text-text">{inc.severity}</span>
            <span className="text-[10px] text-muted">{inc.status}</span>
          </div>
          <p className="text-[10px] text-muted mt-1">{inc.anomaly_type ?? "unknown"}</p>
        </button>
      ))}
    </div>
  );
}