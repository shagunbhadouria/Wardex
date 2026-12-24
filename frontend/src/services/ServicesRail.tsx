import React, { useState } from "react";
import { useServices } from "./useServices";
import { EcgLine } from "./EcgLine";
import { LoadingState, EmptyState, ErrorState } from "../shared/ui/States";

interface Props {
  selectedId: string | null;
  onSelect: (id: string) => void;
  activeIncidentIds: Set<string>;
  onCreated?: () => void;
}

const ENVIRONMENTS = ["production", "staging", "development"] as const;

export function ServicesRail({ selectedId, onSelect, activeIncidentIds, onCreated }: Props): React.ReactElement {
  const { services, loading, error, reload, createService } = useServices();
  const [name, setName] = useState("");
  const [environment, setEnvironment] = useState<string>("production");
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);

  if (loading) return <LoadingState label="Fetching services" />;
  if (error) return <ErrorState message={error} onRetry={() => void reload()} />;

  const handleCreate = async (event: React.FormEvent) => {
    event.preventDefault();
    const trimmed = name.trim();
    if (!trimmed) {
      setCreateError("Enter a service name.");
      return;
    }
    setCreating(true);
    setCreateError(null);
    try {
      const created = await createService(trimmed, environment);
      setName("");
      onCreated?.();
      onSelect(created.id);
    } catch (e) {
      setCreateError(e instanceof Error ? e.message : "Failed to add service");
    } finally {
      setCreating(false);
    }
  };

  return (
    <div className="flex flex-col h-full">
      <div className="flex items-center justify-between mb-3">
        <h2 className="text-lg font-heading">Services</h2>
      </div>
      <form className="mb-3 space-y-2" onSubmit={(e) => void handleCreate(e)}>
        <input
          className="w-full rounded-card border border-line bg-panel p-2 text-xs text-text"
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="Service name"
          aria-label="Service name"
          maxLength={100}
        />
        <select
          className="w-full rounded-card border border-line bg-panel p-2 text-xs text-text"
          value={environment}
          onChange={(e) => setEnvironment(e.target.value)}
          aria-label="Environment"
        >
          {ENVIRONMENTS.map((env) => (
            <option key={env} value={env}>
              {env}
            </option>
          ))}
        </select>
        <button
          type="submit"
          className="w-full rounded-card border border-mint text-mint px-2 py-1 text-xs hover:bg-mint hover:text-ink disabled:opacity-50"
          disabled={creating}
        >
          {creating ? "Adding..." : "Add"}
        </button>
        {createError && <p className="text-flare text-[10px]">{createError}</p>}
      </form>
      {services.length === 0 ? (
        <EmptyState title="No services registered" hint="Add a service to begin monitoring" />
      ) : (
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
      )}
    </div>
  );
}