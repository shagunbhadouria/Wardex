import React from "react";
import { BarChart, Bar, XAxis, YAxis, ResponsiveContainer, Tooltip } from "recharts";
import { LoadingState, EmptyState, ErrorState } from "../shared/ui/States";
import { RadialGauge } from "./RadialGauge";
import { RISK_BAND_CLASS, riskBand } from "./riskBands";
import type { TopFeature } from "./types";
import type { useDeployments } from "./useDeployments";

interface Props {
  hook: ReturnType<typeof useDeployments>;
}

export function DeploymentRisk({ hook }: Props): React.ReactElement {
  const { deployments, loading, error, reload, highlighted } = hook;

  if (loading) return <LoadingState label="Loading deployments" />;
  if (error) return <ErrorState message={error} onRetry={() => void reload()} />;
  if (deployments.length === 0) return <EmptyState title="No deployments" hint="Push to a connected repo" />;

  const latest = deployments[0];

  return (
    <div className="flex flex-col gap-4">
      <RadialGauge score={latest.risk_score} />
      <div className="rounded-card border bg-panel p-3">
        <h3 className="text-sm font-heading text-muted mb-2">History</h3>
        <p className="text-[10px] text-muted mb-2">
          Bars: global model importance, same for every deployment
        </p>
        <div className="space-y-2 max-h-64 overflow-y-auto">
          {deployments.map((d) => {
            const features: TopFeature[] = d.risk_explanation?.top_features ?? [];
            const barData = features.map((f) => ({ name: f.feature, value: f.importance }));
            const band = d.risk_score === null ? null : riskBand(d.risk_score);
            return (
              <div
                key={d.id}
                className={`rounded-card border border-line p-2 ${highlighted.has(d.id) ? "row-highlight" : ""}`}
              >
                <div className="flex items-center justify-between text-xs">
                  <span className="font-mono text-text">{d.commit_sha.slice(0, 7)}</span>
                  <span className="text-muted">{d.author_github}</span>
                  <span
                    className={`font-mono ${
                      band === null ? "text-muted" : RISK_BAND_CLASS[band]
                    }`}
                    data-risk-band={band ?? "none"}
                  >
                    {d.risk_score === null ? "—" : d.risk_score.toFixed(0)}
                  </span>
                </div>
                {barData.length > 0 && (
                  <ResponsiveContainer width="100%" height={40}>
                    <BarChart data={barData} layout="vertical" margin={{ left: 0, right: 0 }}>
                      <XAxis type="number" hide />
                      <YAxis type="category" dataKey="name" hide />
                      <Tooltip labelStyle={{ color: "#111827" }} />
                      <Bar dataKey="value" fill="var(--color-cyan)" />
                    </BarChart>
                  </ResponsiveContainer>
                )}
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}