import React, { useEffect, useReducer, useRef, useState } from "react";
import { useServices } from "./services/useServices";
import { useMetrics } from "./metrics/useMetrics";
import { useIncidents } from "./incidents/useIncidents";
import { useDeployments } from "./deployments/useDeployments";
import { stepperReducer, initialStepperState } from "./incidents/stepperReducer";
import { TopBar } from "./TopBar";
import { ServicesRail } from "./services/ServicesRail";
import { IncidentFeed } from "./incidents/IncidentFeed";
import { DeploymentRisk } from "./deployments/DeploymentRisk";
import { MetricPanel } from "./metrics/MetricPanel";
import { LoadingState, EmptyState, ErrorState } from "./shared/ui/States";
import type { MetricPoint } from "./metrics/MetricPanel";
import { useDashboardSocket } from "./realtime/useWebSocket";
import { IncidentDrawer } from "./incidents/IncidentDrawer";

export function Dashboard(): React.ReactElement {
  const { services, reload: reloadServices } = useServices();
  const [selectedServiceId, setSelectedServiceId] = useState<string | null>(null);
  const { metrics, loading: mLoading, error: mError, reload: reloadMetrics, appendPoint } = useMetrics(selectedServiceId);
  const { incidents, loading: incLoading, error: incError, reload: reloadIncidents } = useIncidents();
  const { deployments, loading: depLoading, error: depError, reload: reloadDeployments, upsert, highlighted } = useDeployments();
  const [incidentId, setIncidentId] = useState<string | null>(null);
  const [stepperState, dispatchStepper] = useReducer(stepperReducer, initialStepperState);
  const [healingGatesMap, setHealingGatesMap] = useState<Map<string, { gate1: boolean; gate2: boolean; gate3: boolean; executed: boolean }>>(new Map());
  const [wsStatus, setWsStatus] = useState<"live" | "reconnecting" | "offline">("reconnecting");
  const selectedServiceIdRef = useRef<string | null>(null);
  selectedServiceIdRef.current = selectedServiceId;

  const getToken = (): string | null => sessionStorage.getItem("wardex.access");

  const handleOpen = () => {
    setWsStatus("live");
    void Promise.all([reloadServices(), reloadIncidents(), reloadDeployments()]);
  };

  const handleMessage = (msg: { event: string; data: Record<string, unknown> }) => {
    const { event, data } = msg;
    switch (event) {
      case "analysis_status": {
        const stage = (data as { stage?: string }).stage ?? "";
        dispatchStepper({ type: "stage", stage });
        break;
      }
      case "incident_diagnosed": {
        dispatchStepper({ type: "diagnosed", data });
        const iid = (data as { incident_id?: string }).incident_id;
        if (iid) {
          setHealingGatesMap((m) => {
            const n = new Map(m);
            n.set(iid, {
              gate1: !!(data as { gate1?: boolean }).gate1,
              gate2: !!(data as { gate2?: boolean }).gate2,
              gate3: !!(data as { gate3?: boolean }).gate3,
              executed: !!(data as { executed?: boolean }).executed,
            });
            return n;
          });
        }
        void reloadIncidents();
        break;
      }
      case "healing_action": {
        const iid = (data as { incident_id?: string }).incident_id;
        if (iid) {
          setHealingGatesMap((m) => {
            const n = new Map(m);
            n.set(iid, {
              gate1: !!(data as { gate1?: boolean }).gate1,
              gate2: !!(data as { gate2?: boolean }).gate2,
              gate3: !!(data as { gate3?: boolean }).gate3,
              executed: !!(data as { executed?: boolean }).executed,
            });
            return n;
          });
        }
        break;
      }
      case "anomaly_detected": {
        const sid = (data as { service_id?: string }).service_id;
        if (sid && sid === selectedServiceIdRef.current) {
          appendPoint(data as unknown as MetricPoint);
        }
        break;
      }
      case "deployment_scored": {
        const dd = data as { deployment_id: string; risk_score: number; top_features?: { feature: string; importance: number; value: number }[] };
        upsert({
          id: dd.deployment_id,
          service_id: selectedServiceIdRef.current ?? "",
          commit_sha: "scored",
          author_github: "",
          risk_score: dd.risk_score,
          outcome: null,
          deployed_at: new Date().toISOString(),
          risk_explanation: { top_features: dd.top_features ?? [] },
        });
        break;
      }
      default:
        break;
    }
  };

  const socketStatus = useDashboardSocket({ getToken, onOpen: handleOpen, onMessage: handleMessage });
  useEffect(() => {
    setWsStatus(socketStatus);
  }, [socketStatus]);

  useEffect(() => {
    if (services.length > 0 && !selectedServiceId) {
      setSelectedServiceId(services[0].id);
    }
  }, [services, selectedServiceId]);

  useEffect(() => {
    void reloadMetrics();
    setIncidentId(null);
    dispatchStepper({ type: "reset" });
  }, [selectedServiceId, reloadMetrics]);



  const activeIncidentIds = new Set(
    incidents.filter((i) => i.status === "open" || i.status === "analyzing" || i.status === "diagnosed").map((i) => i.service_id)
  );

  return (
    <div className="min-h-screen bg-ink grain">
      <TopBar wsStatus={wsStatus} services={services} selectedServiceId={selectedServiceId} incidentPanelOpen={incidentId !== null} />
      <div className="flex h-[calc(100vh-56px)]">
        <aside className="w-64 border-r border-line p-3 overflow-y-auto">
          <ServicesRail selectedId={selectedServiceId} onSelect={setSelectedServiceId} activeIncidentIds={activeIncidentIds} onCreated={() => void reloadServices()} />
        </aside>
        <main className="flex-1 overflow-y-auto p-4">
          {selectedServiceId ? (
            <>
              <div className="grid grid-cols-2 gap-3 mb-4">
                <MetricPanel title="CPU %" metricKey="cpu_percent" data={metrics} />
                <MetricPanel title="Memory %" metricKey="memory_percent" data={metrics} />
                <MetricPanel title="Error rate" metricKey="error_rate" data={metrics} />
                <MetricPanel title="Latency ms" metricKey="api_latency_ms" data={metrics} />
              </div>
              {mLoading && <LoadingState label="Loading metrics" />}
              {mError && <ErrorState message={mError} onRetry={() => void reloadMetrics()} />}
            </>
          ) : (
            <EmptyState title="Select a service" hint="Choose a service from the rail" />
          )}
          <div className="grid grid-cols-2 gap-4 mt-4">
            <div>
              <h2 className="text-sm font-heading text-muted mb-2">Incidents</h2>
              <IncidentFeed
                incidents={incidents}
                services={services}
                loading={incLoading}
                error={incError}
                selectedId={incidentId}
                onSelect={(id) => {
                  setIncidentId(id);
                  dispatchStepper({ type: "reset" });
                }}
                onRetry={() => void reloadIncidents()}
              />
            </div>
            <div>
              <h2 className="text-sm font-heading text-muted mb-2">Deployment risk</h2>
              <DeploymentRisk hook={{ deployments, loading: depLoading, error: depError, reload: reloadDeployments, setDeployments: () => {}, upsert, highlighted }} />
            </div>
          </div>
        </main>
      </div>
      <IncidentDrawer
        incidentId={incidentId}
        onClose={() => setIncidentId(null)}
        stepperState={stepperState}
        onStepper={dispatchStepper}
        healingGates={incidentId ? healingGatesMap.get(incidentId) ?? null : null}
        onResolved={() => {
          void reloadIncidents();
        }}
      />
    </div>
  );
}