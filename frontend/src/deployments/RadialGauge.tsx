import React from "react";
import { RadialBarChart, RadialBar, ResponsiveContainer, PolarAngleAxis } from "recharts";
import { RISK_BAND_CLASS, RISK_BAND_COLOR, riskBand } from "./riskBands";

interface Props {
  score: number | null;
}

export function RadialGauge({ score }: Props): React.ReactElement {
  const value = score ?? 0;
  const band = score === null ? null : riskBand(score);
  const color = band === null ? "var(--color-muted)" : RISK_BAND_COLOR[band];
  const data = [{ name: "risk", value, fill: color }];
  return (
    <div
      className="rounded-card border bg-panel p-4 flex flex-col items-center"
      data-risk-band={band ?? "none"}
    >
      <h3 className="text-sm font-heading text-muted mb-2">Latest risk score</h3>
      <ResponsiveContainer width="100%" height={180}>
        <RadialBarChart
          innerRadius="70%"
          outerRadius="100%"
          data={data}
          startAngle={180}
          endAngle={0}
        >
          <PolarAngleAxis type="number" domain={[0, 100]} angleAxisId={0} tick={false} />
          <RadialBar dataKey="value" cornerRadius={6} fill={color} />
        </RadialBarChart>
      </ResponsiveContainer>
      <p
        className={`font-mono text-2xl -mt-8 ${
          band === null ? "text-muted" : RISK_BAND_CLASS[band]
        }`}
      >
        {score === null ? "—" : score.toFixed(0)}
      </p>
    </div>
  );
}
