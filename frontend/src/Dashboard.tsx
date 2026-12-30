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
import { parseGate, type HealingGates } from "./incidents/gates";

function gatesFromEvent(data: Record<string, unknown>): HealingGates {
  return {
    gate1: parseGate(data.gate1),
    gate2: parseGate(data.gate2),
    gate3: parseGate(data.gate3),
    executed: parseGate(data.executed),
    action_type: typeof data.action_type === "string" ? data.action_type : null,
  };
}

export function Dashboard(): React.ReactElement {
  const { services, reload: reloadServices } = useServices();
  const [selectedServiceId, setSelectedServiceId] = useState<string | null>(null);
  const { metrics, loading: mLoading, error: mError, reload: reloadMetrics, appendPoint } = useMetrics(selectedServiceId);
  const { incidents, loading: incLoading, error: incError, reload: reloadIncidents } = useIncidents();
  const { deployments, loading: depLoading, error: depError, reload: reloadDeployments, upsert, highlight, highlighted } = useDeployments();
  const [incidentId, setIncidentId] = useState<string | null>(null);
  const [stepperState, dispatchStepper] = useReducer(stepperReducer, initialStepperState);
  const [healingGatesMap, setHealingGatesMap] = useState<Map<string, HealingGates>>(new Map());
  const [chaosError, setChaosError] = useState<string | null>(null);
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
            n.set(iid, gatesFromEvent(data));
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
            n.set(iid, gatesFromEvent(data));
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
        const id = (data as { deployment_id?: string }).deployment_id;
        if (id) {
          // The event carries no commit/author fields. Refetch the real row
          // instead of inventing one, then highlight it.
          void reloadDeployments().then(() => highlight(id));
        }
        break;
      }
      case "chaos_inject_failed": {
        const d = data as { scenario?: string; error?: string };
        setChaosError(`Chaos scenario ${d.scenario ?? "run"} failed: ${d.error ?? "unknown error"}`);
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
      {chaosError && (
        <div role="alert" className="flex items-center justify-between gap-3 border-b border-line bg-panel px-4 py-2 text-xs text-flare">
          <span>{chaosError}</span>
          <button type="button" className="text-muted hover:text-text" onClick={() => setChaosError(null)}>
            Dismiss
          </button>
        </div>
      )}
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
              <DeploymentRisk hook={{ deployments, loading: depLoading, error: depError, reload: reloadDeployments, setDeployments: () => {}, upsert, highlight, highlighted }} />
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