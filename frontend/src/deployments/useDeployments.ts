import { useCallback, useEffect, useState } from "react";
import { apiRequest } from "../shared/api/client";
import type { Deployment } from "./types";

interface DeploymentListResponse {
  deployments: Deployment[];
}

export function useDeployments() {
  const [deployments, setDeployments] = useState<Deployment[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [highlighted, setHighlighted] = useState<Set<string>>(new Set());

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await apiRequest<DeploymentListResponse>("/deployments?limit=50");
      setDeployments([...data.deployments].sort((a, b) => new Date(b.deployed_at).getTime() - new Date(a.deployed_at).getTime()));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load deployments");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const highlight = useCallback((id: string) => {
    setHighlighted((prev) => new Set(prev).add(id));
    window.setTimeout(() => {
      setHighlighted((prev) => {
        const next = new Set(prev);
        next.delete(id);
        return next;
      });
    }, 2000);
  }, []);

  const upsert = useCallback((deployment: Deployment) => {
    setDeployments((prev) => {
      const exists = prev.some((d) => d.id === deployment.id);
      if (exists) return prev.map((d) => (d.id === deployment.id ? deployment : d));
      return [deployment, ...prev];
    });
    highlight(deployment.id);
  }, [highlight]);

  return { deployments, loading, error, reload: load, setDeployments, upsert, highlight, highlighted };
}