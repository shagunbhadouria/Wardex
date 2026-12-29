export const RISK_LOW_MAX_EXCLUSIVE = 40;
export const RISK_HIGH_MIN = 70;

export type RiskBand = "low" | "medium" | "high";

export function riskBand(score: number): RiskBand {
  if (score < RISK_LOW_MAX_EXCLUSIVE) return "low";
  if (score < RISK_HIGH_MIN) return "medium";
  return "high";
}

export const RISK_BAND_CLASS: Record<RiskBand, string> = {
  low: "text-mint",
  medium: "text-amber",
  high: "text-flare",
};

export const RISK_BAND_COLOR: Record<RiskBand, string> = {
  low: "var(--color-mint)",
  medium: "var(--color-amber)",
  high: "var(--color-flare)",
};
