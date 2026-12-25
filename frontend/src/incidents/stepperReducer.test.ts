import { describe, expect, it } from "vitest";
import { stepperReducer, initialStepperState } from "./stepperReducer";

describe("stepperReducer", () => {
  it("advances stages", () => {
    let s = stepperReducer(initialStepperState, { type: "stage", stage: "coordinator" });
    expect(s.activeIndex).toBe(0);
    s = stepperReducer(s, { type: "stage", stage: "analyzing" });
    expect(s.activeIndex).toBe(1);
    s = stepperReducer(s, { type: "stage", stage: "validating" });
    expect(s.activeIndex).toBe(2);
    s = stepperReducer(s, { type: "stage", stage: "complete" });
    expect(s.status).toBe("complete");
  });
  it("counts rejected claims on diagnosed", () => {
    const s = stepperReducer(initialStepperState, {
      type: "diagnosed",
      data: { rejected_claims: [1, 2], supported_claims: [1, 2, 3] },
    });
    expect(s.rejected).toBe(2);
    expect(s.supported).toBe(3);
  });
  it("resets", () => {
    const s = stepperReducer(initialStepperState, { type: "reset" });
    expect(s).toEqual(initialStepperState);
  });
  it("hydrates a diagnosed incident from saved claims", () => {
    const s = stepperReducer(initialStepperState, {
      type: "hydrate",
      data: { status: "diagnosed", supported_claims: [{}, {}], rejected_claims: [{}] },
    });
    expect(s.activeIndex).toBe(3);
    expect(s.status).toBe("complete");
    expect(s.supported).toBe(2);
    expect(s.rejected).toBe(1);
  });
  it("hydrates a resolved incident as complete", () => {
    const s = stepperReducer(initialStepperState, {
      type: "hydrate",
      data: { status: "resolved", supported_claims: [{}], rejected_claims: [] },
    });
    expect(s.activeIndex).toBe(3);
    expect(s.status).toBe("complete");
    expect(s.supported).toBe(1);
    expect(s.rejected).toBe(0);
  });
});