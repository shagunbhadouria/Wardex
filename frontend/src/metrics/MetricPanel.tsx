import React from "react";
import { LineChart, Line, XAxis, YAxis, Tooltip, ResponsiveContainer } from "recharts";
import { CountUp } from "../shared/ui/CountUp";

export interface MetricPoint {
  id?: number;
  name?: string;
  recorded_at: string;
  cpu_percent: number;
  memory_percent: number;
  error_rate: number;
  api_latency_ms: number;
  anomaly_score?: number | null;
  is_anomalous?: boolean;
}

interface MetricPanelProps {
  title: string;
  metricKey: "cpu_percent" | "memory_percent" | "error_rate" | "api_latency_ms";
  data: MetricPoint[];
}

export function MetricPanel({ title, metricKey, data }: MetricPanelProps): React.ReactElement {
  const colorMap: Record<string, string> = {
    cpu_percent: "var(--color-mint)",
    memory_percent: "var(--color-amber)",
    error_rate: "var(--color-flare)",
    api_latency_ms: "var(--color-cyan)",
  };
  const stroke = colorMap[metricKey];

  const chartData = data.map((d) => ({
    name: d.recorded_at,
    value: d[metricKey],
    anomalous: d.is_anomalous ?? false,
    score: d.anomaly_score ?? null,
  }));

  const renderDot = (props: { cx?: number; cy?: number; payload?: { anomalous?: boolean } }) => {
    const { cx, cy, payload } = props;
    if (cx == null || cy == null) return <g />;
    if (payload?.anomalous) {
      return (
        <g>
          <circle cx={cx} cy={cy} r={6} fill={stroke} opacity={0.25} />
          <circle cx={cx} cy={cy} r={3} fill={stroke} />
        </g>
      );
    }
    return <circle cx={cx} cy={cy} r={2} fill={stroke} opacity={0.6} />;
  };

  return (
    <div className="rounded-card border bg-panel p-3">
      <h3 className="text-xs font-heading text-muted mb-2">{title}</h3>
      <ResponsiveContainer width="100%" height={160}>
        <LineChart data={chartData} margin={{ top: 4, right: 4, left: 0, bottom: 0 }}>
          <XAxis dataKey="name" hide />
          <YAxis tick={{ fontSize: 9, fill: "var(--color-muted)" }} width={32} />
          <Tooltip
            contentStyle={{ background: "var(--color-panel)", border: "1px solid var(--color-line)", fontSize: 11 }}
            labelStyle={{ color: "var(--color-muted)" }}
          />
          <Line
            type="monotone"
            dataKey="value"
            stroke={stroke}
            strokeWidth={1.5}
            dot={renderDot}
            isAnimationActive={false}
          />
        </LineChart>
      </ResponsiveContainer>
      <div className="mt-1 flex justify-between text-[10px] text-muted">
        <span>
          <CountUp value={data.length} /> readings
        </span>
        <span>
          <CountUp value={data.filter((d) => d.is_anomalous).length} /> anomalous
        </span>
      </div>
    </div>
  );
}