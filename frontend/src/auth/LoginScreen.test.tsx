import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";

afterEach(() => {
  cleanup();
  vi.unstubAllEnvs();
  vi.doUnmock("./AuthContext");
  vi.resetModules();
});

async function renderLogin(flag: string | undefined) {
  vi.resetModules();
  vi.stubEnv("VITE_ENABLE_TOKEN_LOGIN", flag ?? "");
  vi.doMock("./AuthContext", () => ({
    useAuth: () => ({ loginWithGoogleCode: vi.fn(), loginWithToken: vi.fn() }),
  }));
  const { LoginScreen } = await import("./LoginScreen");
  return render(<LoginScreen />);
}

describe("LoginScreen token login", () => {
  it("hides the token paste box by default", async () => {
    await renderLogin(undefined);
    expect(screen.queryByText("Developer: paste access token")).toBeNull();
    expect(screen.queryByText("Use token")).toBeNull();
  });

  it("hides the token paste box when the flag is false", async () => {
    await renderLogin("false");
    expect(screen.queryByText("Developer: paste access token")).toBeNull();
  });

  it("shows the token paste box only when explicitly enabled", async () => {
    await renderLogin("true");
    expect(screen.getByText("Developer: paste access token")).toBeTruthy();
    expect(screen.getByText("Use token")).toBeTruthy();
  });
});
