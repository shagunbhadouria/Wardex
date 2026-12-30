export interface HealingGates {
  gate1: boolean | null;
  gate2: boolean | null;
  gate3: boolean | null;
  executed: boolean | null;
  action_type?: string | null;
}

export function parseGate(value: unknown): boolean | null {
  return typeof value === "boolean" ? value : null;
}

export function gateLabel(value: boolean | null): "passed" | "failed" | "unknown" {
  if (value === true) return "passed";
  if (value === false) return "failed";
  return "unknown";
}

export function gateOutcome(gates: HealingGates | null): string {
  if (!gates) return "gate status unknown";
  if (gates.gate1 === null || gates.gate2 === null || gates.gate3 === null) {
    return "gate status unknown";
  }
  if (!(gates.gate1 && gates.gate2 && gates.gate3)) {
    return "blocked by a gate";
  }
  if (gates.executed === null) {
    return "gates passed, execution status unknown";
  }
  if (gates.executed) return "executed";
  if (gates.action_type === "resource_scale_up" || gates.action_type === "alert_escalation") {
    return "gates passed, operator action required";
  }
  return "gates passed, not executed";
}
