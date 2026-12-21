export type StepperStage = "coordinator" | "analyzing" | "validating" | "complete" | "failed";

export interface StepperState {
  activeIndex: number;
  status: "idle" | "running" | "complete" | "failed";
  supported: number;
  rejected: number;
  rejectedClaims: unknown[];
}

export const initialStepperState: StepperState = {
  activeIndex: 0,
  status: "idle",
  supported: 0,
  rejected: 0,
  rejectedClaims: [],
};

const STAGE_INDEX: Record<string, number> = {
  coordinator: 0,
  analyzing: 1,
  validating: 2,
  complete: 3,
  failed: 3,
};

export type StepperAction =
  | { type: "reset" }
  | { type: "stage"; stage: string; summary?: string }
  | { type: "diagnosed"; data: Record<string, unknown> }
  | { type: "failed" };

export function stepperReducer(state: StepperState, action: StepperAction): StepperState {
  switch (action.type) {
    case "reset":
      return { ...initialStepperState };
    case "stage": {
      const idx = STAGE_INDEX[action.stage] ?? state.activeIndex;
      const status =
        action.stage === "complete"
          ? "complete"
          : action.stage === "failed"
            ? "failed"
            : "running";
      return { ...state, activeIndex: Math.max(state.activeIndex, idx), status };
    }
    case "diagnosed": {
      const rejected = Array.isArray(action.data.rejected_claims)
        ? action.data.rejected_claims.length
        : 0;
      const supported = Array.isArray(action.data.supported_claims)
        ? action.data.supported_claims.length
        : Array.isArray(action.data.claims)
          ? action.data.claims.length
          : state.supported;
      return {
        ...state,
        rejected,
        supported,
        rejectedClaims: Array.isArray(action.data.rejected_claims) ? action.data.rejected_claims : [],
        activeIndex: 3,
        status: "complete",
      };
    }
    case "failed":
      return { ...state, status: "failed" };
    default:
      return state;
  }
}