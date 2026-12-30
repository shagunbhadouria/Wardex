import React, { useEffect, useState } from "react";
import { apiRequest } from "../shared/api/client";
import { ApiError } from "../shared/api/errors";
import { LoadingState, ErrorState } from "../shared/ui/States";
import { IconLock } from "../shared/ui/Icons";
import { stepperReducer, type StepperState } from "./stepperReducer";
import { gateLabel, gateOutcome, parseGate, type HealingGates } from "./gates";
import type { Incident, IncidentDetailResponse } from "./types";

interface Props {
  incidentId: string | null;
  onClose: () => void;
  stepperState: StepperState;
  onStepper: (action: Parameters<typeof stepperReducer>[1]) => void;
  healingGates: HealingGates | null;
  onResolved: () => void;
}

export function IncidentDrawer({ incidentId, onClose, stepperState, onStepper, healingGates, onResolved }: Props): React.ReactElement | null {
  const [detail, setDetail] = useState<IncidentDetailResponse | null>(null);
  const [apiGates, setApiGates] = useState<HealingGates | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notes, setNotes] = useState("");
  const [resolveError, setResolveError] = useState<string | null>(null);
  const [postmortem, setPostmortem] = useState<string | null>(null);
  const [resolving, setResolving] = useState(false);

  useEffect(() => {
    if (!incidentId) {
      setDetail(null);
      return;
    }
    let cancelled = false;
    setLoading(true);
    setError(null);
    setPostmortem(null);
    setNotes("");
    setResolveError(null);
    onStepper({ type: "reset" });
    void (async () => {
      try {
        const data = await apiRequest<IncidentDetailResponse>(`/incidents/${incidentId}`);
        if (!cancelled) {
          setDetail(data);
          if (data.incident) {
            onStepper({
              type: "hydrate",
              data: {
                status: data.incident.status,
                supported_claims: data.incident.supported_claims,
                rejected_claims: data.incident.rejected_claims,
              },
            });
          }
          const r = (data.remediations ?? [])[0] as Record<string, unknown> | undefined;
          if (r) {
            setApiGates({
              gate1: parseGate(r.gate1_passed),
              gate2: parseGate(r.gate2_passed),
              gate3: parseGate(r.gate3_passed),
              executed: parseGate(r.executed),
              action_type: typeof r.action_type === "string" ? r.action_type : null,
            });
          } else {
            setApiGates(null);
          }
        }
      } catch (e) {
        if (!cancelled) setError(e instanceof Error ? e.message : "Failed to load");
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [incidentId, onStepper]);

  if (!incidentId) return null;

  const incident = detail?.incident ?? null;
  const isResolved = incident?.status === "resolved" || Boolean(incident?.resolved_at);
  const savedPostmortem = postmortem ?? incident?.postmortem ?? null;
  const effectiveGates = healingGates ?? apiGates;
  const confidence = incident?.confidence_score ?? null;
  const rootCauseLabel =
    confidence === 0 || confidence === null ? "rule-based fallback, not LLM-verified" : null;

  const handleResolve = async () => {
    setResolving(true);
    setResolveError(null);
    try {
      const res = await apiRequest<{ incident: Incident; postmortem: string }>(
        `/incidents/${incidentId}/resolve`,
        { method: "POST", body: JSON.stringify({ notes: notes || undefined }) }
      );
      setPostmortem(res.postmortem);
      setDetail((prev) => (prev ? { ...prev, incident: res.incident ?? prev.incident } : prev));
      if (res.incident) {
        onStepper({
          type: "hydrate",
          data: {
            status: res.incident.status,
            supported_claims: res.incident.supported_claims,
            rejected_claims: res.incident.rejected_claims,
          },
        });
      }
      onResolved();
    } catch (e) {
      if (e instanceof ApiError && e.code === "ALREADY_RESOLVED") {
        setResolveError("This incident is already resolved.");
      } else {
        setResolveError(e instanceof Error ? e.message : "Resolve failed");
      }
    } finally {
      setResolving(false);
    }
  };

  const steps = ["Coordinator", "Analyzing", "Validating", "Complete"];

  return (
    <div className="fixed inset-y-0 right-0 w-full max-w-xl bg-ink border-l border-line z-40 overflow-y-auto p-4 grain">
      <div className="flex items-center justify-between mb-4">
        <h2 className="text-lg font-heading">Incident detail</h2>
        <button type="button" className="text-muted hover:text-text" onClick={onClose}>
          Close
        </button>
      </div>

      {loading && <LoadingState label="Loading incident" />}
      {error && <ErrorState message={error} />}
      {!loading && !error && incident && (
        <div className="space-y-4">
          <div>
            <p className="text-xs text-muted">Status: {incident.status}</p>
            <p className="text-xs text-muted">Severity: {incident.severity}</p>
            <p className="text-xs text-muted">Anomaly: {incident.anomaly_type ?? "unknown"}</p>
          </div>

          <div className="flex gap-2">
            {steps.map((label, idx) => (
              <div key={label} className="flex-1">
                <div
                  className={`h-2 rounded-full ${
                    idx <= stepperState.activeIndex ? "bg-cyan" : "bg-line"
                  }`}
                />
                <p className="text-[10px] text-muted mt-1">{label}</p>
              </div>
            ))}
          </div>
          {stepperState.status === "failed" && <p className="text-flare text-xs">Analysis failed</p>}

          <div className="flex gap-2 text-xs">
            <span className="rounded-full border border-line px-2 py-1 text-mint">
              {stepperState.supported} supported
            </span>
            <span className="rounded-full border border-line px-2 py-1 text-flare">
              {stepperState.rejected} rejected
            </span>
          </div>
          {stepperState.rejectedClaims.length > 0 && (
            <ul className="text-[10px] text-muted space-y-1">
              {stepperState.rejectedClaims.map((c, i) => (
                <li key={i}>{String((c as { detail?: string }).detail ?? "")}</li>
              ))}
            </ul>
          )}

          <div>
            <h3 className="text-sm font-heading text-muted mb-1">Validated findings</h3>
            <p className="text-sm text-text">{incident.root_cause ?? "Not established"}</p>
            {rootCauseLabel && <p className="text-xs text-amber mt-1">{rootCauseLabel}</p>}
            <p className="text-xs text-muted mt-1">
              Confidence: {confidence === null ? "—" : confidence.toFixed(2)}
            </p>
          </div>

          <div>
            <h3 className="text-sm font-heading text-muted mb-1">Claims</h3>
            <div className="flex gap-2 text-xs mb-2">
              <span className="rounded-full border border-line px-2 py-1 text-mint">
                {(incident.supported_claims ?? []).length} supported
              </span>
              <span className="rounded-full border border-line px-2 py-1 text-flare">
                {(incident.rejected_claims ?? []).length} rejected
              </span>
            </div>
            {(incident.rejected_claims ?? []).length > 0 && (
              <ul className="text-[10px] text-muted space-y-1">
                {(incident.rejected_claims ?? []).map((c, i) => (
                  <li key={i}>{String((c as { detail?: string }).detail ?? "")}</li>
                ))}
              </ul>
            )}
          </div>

          <div>
            <h3 className="text-sm font-heading text-muted mb-1">Healing gates</h3>
            <div className="flex gap-4">
              {["Gate 1", "Gate 2", "Gate 3"].map((g, idx) => {
                const passed = effectiveGates
                  ? [effectiveGates.gate1, effectiveGates.gate2, effectiveGates.gate3][idx]
                  : null;
                const label = gateLabel(passed);
                return (
                  <div key={g} className="flex flex-col items-center text-xs text-muted">
                    <IconLock open={passed === true} />
                    <span className={passed === true ? "text-mint" : "text-muted"}>{g}</span>
                    <span className="text-[10px]">{label}</span>
                  </div>
                );
              })}
            </div>
            <p className="text-[10px] text-muted mt-1">{gateOutcome(effectiveGates)}</p>
          </div>

          <div>
            <h3 className="text-sm font-heading text-muted mb-1">LLM calls</h3>
            <table className="w-full text-xs">
              <thead>
                <tr className="text-muted">
                  <th className="text-left">Stage</th>
                  <th className="text-left">Model</th>
                  <th className="text-right">Latency</th>
                  <th className="text-right">Tokens</th>
                </tr>
              </thead>
              <tbody>
                {(detail?.llm_calls ?? []).map((c, i) => (
                  <tr key={i} className="border-t border-line">
                    <td className="py-1">{String(c.stage ?? "")}</td>
                    <td className="py-1">{String(c.model ?? "")}</td>
                    <td className="py-1 text-right">{String(c.latency_ms ?? "")}ms</td>
                    <td className="py-1 text-right">
                      {String(c.prompt_tokens ?? "")}/{String(c.completion_tokens ?? "")}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {!isResolved && (
            <div>
              <h3 className="text-sm font-heading text-muted mb-1">Resolve</h3>
              <textarea
                className="w-full rounded-card border border-line bg-panel p-2 text-xs text-text"
                rows={3}
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                placeholder="Notes (optional)"
              />
              <button
                type="button"
                className="mt-2 rounded-card border border-mint text-mint px-3 py-1 text-xs hover:bg-mint hover:text-ink disabled:opacity-50"
                onClick={() => void handleResolve()}
                disabled={resolving}
              >
                {resolving ? "Resolving..." : "Resolve"}
              </button>
              {resolveError && <p className="text-flare text-xs mt-2">{resolveError}</p>}
            </div>
          )}

          <div>
            <h3 className="text-sm font-heading text-muted mb-1">Postmortem</h3>
            {savedPostmortem ? (
              <pre className="text-[10px] text-muted whitespace-pre-wrap border border-line rounded-card p-2">
                {savedPostmortem}
              </pre>
            ) : (
              <p className="text-xs text-muted">No postmortem saved yet.</p>
            )}
          </div>

          {(detail?.similar_past?.length ?? 0) > 0 && (
            <div>
              <h3 className="text-sm font-heading text-muted mb-1">Similar past</h3>
              <ul className="text-xs text-muted space-y-1">
                {detail!.similar_past.map((p, i) => (
                  <li key={i}>{String(p.root_cause ?? p.id ?? "")}</li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}
    </div>
  );
}