export type ConnectionStatus = "live" | "reconnecting" | "offline";

export interface ConnectionState {
  status: ConnectionStatus;
  attempt: number;
}

export type ConnectionAction =
  | { type: "open" }
  | { type: "close" }
  | { type: "offline" }
  | { type: "reset" };

export const initialConnectionState: ConnectionState = {
  status: "reconnecting",
  attempt: 0,
};

export function connectionReducer(state: ConnectionState, action: ConnectionAction): ConnectionState {
  switch (action.type) {
    case "open":
      return { status: "live", attempt: 0 };
    case "close":
      return { status: "reconnecting", attempt: state.attempt + 1 };
    case "offline":
      return { status: "offline", attempt: state.attempt };
    case "reset":
      return initialConnectionState;
    default:
      return state;
  }
}