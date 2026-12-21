import React from "react";
import { RadialBarChart, RadialBar, ResponsiveContainer, PolarAngleAxis } from "recharts";

interface Props {
  score: number | null;
}

export function RadialGauge({ score }: Props): React.ReactElement {
  const value = score ?? 0;
  const data = [{ name: "risk", value, fill: "var(--color-flare)" }];
  return (
    <div className="rounded-card border bg-panel p-4 flex flex-col items-center">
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
          <RadialBar dataKey="value" cornerRadius={6} fill="var(--color-flare)" />
        </RadialBarChart>
      </ResponsiveContainer>
      <p className="font-mono text-2xl text-text -mt-8">
        {score === null ? "—" : score.toFixed(0)}
      </p>
    </div>
  );
}