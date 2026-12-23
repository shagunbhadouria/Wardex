import React from "react";
import { useServices } from "./useServices";
import { EcgLine } from "./EcgLine";
import { LoadingState, EmptyState, ErrorState } from "../shared/ui/States";

interface Props {
  selectedId: string | null;
  onSelect: (id: string) => void;
  activeIncidentIds: Set<string>;
}

export function ServicesRail({ selectedId, onSelect, activeIncidentIds }: Props): React.ReactElement {
  const { services, loading, error, reload, createService } = useServices();

  if (loading) return <LoadingState label="Fetching services" />;
  if (error) return <ErrorState message={error} onRetry={() => void reload()} />;
  if (services.length === 0) return <EmptyState title="No services registered" hint="Add a service to begin monitoring" />;

  return (
    <div className="flex flex-col h-full">
      <div className="flex items-center justify-between mb-3">
        <h2 className="text-lg font-heading">Services</h2>
        <button
          type="button"
          className="rounded-card border border-mint text-mint px-2 py-1 text-xs hover:bg-mint hover:text-ink"
          onClick={() => void createService("new-service", "development").then((s) => onSelect(s.id))}
        >
          Add
        </button>
      </div>
      <div className="flex flex-col gap-2 overflow-y-auto">
        {services.map((svc) => {
          const active = activeIncidentIds.has(svc.id);
          const selected = selectedId === svc.id;
          return (
            <button
              key={svc.id}
              type="button"
              onClick={() => onSelect(svc.id)}
              className={`text-left rounded-card border p-2 transition ${
                selected ? "border-mint bg-panel" : "border-line bg-panel/60 hover:border-muted"
              }`}
            >
              <div className="flex items-center justify-between mb-1">
                <span className="font-mono text-xs text-text truncate">{svc.name}</span>
                <span className="text-[10px] text-muted">{svc.environment}</span>
              </div>
              <EcgLine activeIncident={active} />
            </button>
          );
        })}
      </div>
    </div>
  );
}