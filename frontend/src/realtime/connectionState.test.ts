import { describe, expect, it } from "vitest";
import { connectionReducer, initialConnectionState } from "./connectionState";

describe("connectionReducer", () => {
  it("marks live on open", () => {
    const next = connectionReducer(initialConnectionState, { type: "open" });
    expect(next.status).toBe("live");
    expect(next.attempt).toBe(0);
  });
  it("increments attempt on close", () => {
    const next = connectionReducer(initialConnectionState, { type: "close" });
    expect(next.status).toBe("reconnecting");
    expect(next.attempt).toBe(1);
  });
  it("marks offline", () => {
    const next = connectionReducer(initialConnectionState, { type: "offline" });
    expect(next.status).toBe("offline");
  });
});