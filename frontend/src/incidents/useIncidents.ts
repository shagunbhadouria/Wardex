import { useCallback, useEffect, useState } from "react";
import { apiRequest } from "../shared/api/client";
import type { Incident } from "./types";

interface IncidentListResponse {
  incidents: Incident[];
  total: number;
}

export function useIncidents() {
  const [incidents, setIncidents] = useState<Incident[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await apiRequest<IncidentListResponse>("/incidents?limit=50");
      setIncidents([...data.incidents].sort((a, b) => new Date(b.detected_at).getTime() - new Date(a.detected_at).getTime()));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load incidents");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const resolveIncident = useCallback(async (id: string, notes?: string) => {
    return apiRequest<{ incident: Incident; postmortem: string }>(`/incidents/${id}/resolve`, {
      method: "POST",
      body: JSON.stringify({ notes }),
    });
  }, []);

  return { incidents, loading, error, reload: load, setIncidents, resolveIncident };
}