import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { DeploymentRisk } from "./DeploymentRisk";
import type { useDeployments } from "./useDeployments";

vi.mock("recharts", () => ({
  ResponsiveContainer: () => null,
  RadialBarChart: () => null,
  RadialBar: () => null,
  PolarAngleAxis: () => null,
  BarChart: () => null,
  Bar: () => null,
  XAxis: () => null,
  YAxis: () => null,
  Tooltip: () => null,
}));

afterEach(cleanup);

function fakeHook(score: number | null): ReturnType<typeof useDeployments> {
  return {
    deployments: [
      {
        id: "d1",
        service_id: "s1",
        commit_sha: "abcdef1234567",
        author_github: "dev",
        risk_score: score,
        outcome: null,
        deployed_at: "2026-12-29T10:00:00Z",
        risk_explanation: {
          top_features: [{ feature: "lines_changed", importance: 0.4, value: 350 }],
        },
      },
    ],
    loading: false,
    error: null,
    reload: vi.fn(),
    setDeployments: vi.fn(),
    upsert: vi.fn(),
    highlighted: new Set<string>(),
  } as unknown as ReturnType<typeof useDeployments>;
}

describe("DeploymentRisk", () => {
  it("labels the feature bars as global model importance", () => {
    render(<DeploymentRisk hook={fakeHook(30)} />);
    expect(screen.getByText(/global model importance/i)).toBeTruthy();
  });
});
