import { useCallback, useEffect, useState } from "react";
import { apiRequest } from "../shared/api/client";
import type { Service } from "./types";

interface ServiceListResponse {
  services: Service[];
}

export function useServices() {
  const [services, setServices] = useState<Service[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await apiRequest<ServiceListResponse>("/services");
      setServices(data.services);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load services");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const createService = useCallback(async (name: string, environment: string) => {
    const created = await apiRequest<Service>("/services", {
      method: "POST",
      body: JSON.stringify({ name, environment }),
    });
    setServices((prev) => [...prev, created]);
    return created;
  }, []);

  return { services, loading, error, reload: load, createService };
}