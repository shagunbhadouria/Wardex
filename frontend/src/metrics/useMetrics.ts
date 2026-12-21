import { useCallback, useEffect, useRef, useState } from "react";
import { apiRequest } from "../shared/api/client";
import type { MetricPoint } from "./MetricPanel";

interface MetricListResponse {
  metrics: MetricPoint[];
}

export function useMetrics(serviceId: string | null) {
  const [metrics, setMetrics] = useState<MetricPoint[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const pollRef = useRef<number | null>(null);

  const load = useCallback(async () => {
    if (!serviceId) return;
    setLoading(true);
    setError(null);
    try {
      const data = await apiRequest<MetricListResponse>(`/services/${serviceId}/metrics?limit=60`);
      const sorted = [...data.metrics].sort(
        (a, b) => new Date(a.recorded_at).getTime() - new Date(b.recorded_at).getTime()
      );
      setMetrics(sorted);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load metrics");
    } finally {
      setLoading(false);
    }
  }, [serviceId]);

  useEffect(() => {
    void load();
    if (pollRef.current) window.clearInterval(pollRef.current);
    pollRef.current = window.setInterval(() => {
      void load();
    }, 10000);
    return () => {
      if (pollRef.current) window.clearInterval(pollRef.current);
    };
  }, [load]);

  const appendPoint = useCallback((point: MetricPoint) => {
    setMetrics((prev) => {
      if (prev.some((p) => p.recorded_at === point.recorded_at && p.id === point.id)) return prev;
      const next = [...prev, point].sort(
        (a, b) => new Date(a.recorded_at).getTime() - new Date(b.recorded_at).getTime()
      );
      return next.slice(-60);
    });
  }, []);

  return { metrics, loading, error, reload: load, appendPoint };
}