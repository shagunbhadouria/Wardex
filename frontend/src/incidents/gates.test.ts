import { describe, expect, it } from "vitest";
import { gateLabel, gateOutcome, parseGate } from "./gates";

describe("gates", () => {
  it("returns null for missing gate fields instead of false", () => {
    expect(parseGate(undefined)).toBeNull();
    expect(parseGate(null)).toBeNull();
    expect(parseGate("yes")).toBeNull();
    expect(parseGate(false)).toBe(false);
    expect(parseGate(true)).toBe(true);
  });

  it("labels missing gate values as unknown", () => {
    expect(gateLabel(null)).toBe("unknown");
    expect(gateLabel(true)).toBe("passed");
    expect(gateLabel(false)).toBe("failed");
  });

  it("distinguishes blocked gates from operator action required", () => {
    expect(
      gateOutcome({ gate1: true, gate2: false, gate3: true, executed: false })
    ).toBe("blocked by a gate");
    expect(
      gateOutcome({
        gate1: true,
        gate2: true,
        gate3: true,
        executed: false,
        action_type: "alert_escalation",
      })
    ).toBe("gates passed, operator action required");
    expect(
      gateOutcome({
        gate1: true,
        gate2: true,
        gate3: true,
        executed: false,
        action_type: "resource_scale_up",
      })
    ).toBe("gates passed, operator action required");
    expect(
      gateOutcome({
        gate1: true,
        gate2: true,
        gate3: true,
        executed: true,
        action_type: "container_restart",
      })
    ).toBe("executed");
  });

  it("reports unknown status when a gate field is missing", () => {
    expect(
      gateOutcome({ gate1: true, gate2: null, gate3: true, executed: false })
    ).toBe("gate status unknown");
    expect(gateOutcome(null)).toBe("gate status unknown");
  });
});
