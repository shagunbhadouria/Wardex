import { describe, expect, it } from "vitest";
import { backoffDelay } from "./backoff";

describe("backoffDelay", () => {
  it("starts at 1s", () => {
    expect(backoffDelay(1)).toBe(1000);
  });
  it("doubles each attempt", () => {
    expect(backoffDelay(2)).toBe(2000);
    expect(backoffDelay(3)).toBe(4000);
  });
  it("caps at 30s", () => {
    expect(backoffDelay(10)).toBe(30000);
  });
});