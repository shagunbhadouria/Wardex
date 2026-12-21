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
});