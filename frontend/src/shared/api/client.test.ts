import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "./errors";
import { apiRequest, clearTokens, getAccessToken, revokeSession, setTokens } from "./client";

function mockResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("apiRequest", () => {
  beforeEach(() => {
    clearTokens();
    setTokens("access-1", "refresh-1");
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("returns data from a success envelope", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        mockResponse(200, { success: true, data: { id: "1" }, error: null, meta: {} })
      )
    );
    const data = await apiRequest<{ id: string }>("/services");
    expect(data).toEqual({ id: "1" });
  });

  it("throws ApiError on non-success envelope", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        mockResponse(400, {
          success: false,
          data: null,
          error: { code: "VALIDATION_ERROR", message: "bad", fields: null },
          meta: {},
        })
      )
    );
    await expect(apiRequest("/services")).rejects.toBeInstanceOf(ApiError);
  });

  it("refreshes token on 401 and retries once", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        mockResponse(401, { success: false, data: null, error: { code: "UNAUTHORIZED", message: "expired", fields: null }, meta: {} })
      )
      .mockResolvedValueOnce(
        mockResponse(200, { success: true, data: { token: "new-access", refresh_token: "new-refresh" }, error: null, meta: {} })
      )
      .mockResolvedValueOnce(
        mockResponse(200, { success: true, data: { id: "2" }, error: null, meta: {} })
      );
    vi.stubGlobal("fetch", fetchMock);
    const data = await apiRequest<{ id: string }>("/services");
    expect(data).toEqual({ id: "2" });
    expect(fetchMock).toHaveBeenCalledTimes(3);
  });

  it("returns to login when refresh fails", async () => {
    const handler = vi.fn();
    const { configureAuthFailure } = await import("./client");
    configureAuthFailure(handler);
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        mockResponse(401, { success: false, data: null, error: { code: "UNAUTHORIZED", message: "expired", fields: null }, meta: {} })
      )
      .mockResolvedValueOnce(
        mockResponse(401, { success: false, data: null, error: { code: "TOKEN_EXPIRED", message: "bad refresh", fields: null }, meta: {} })
      );
    vi.stubGlobal("fetch", fetchMock);
    await expect(apiRequest("/services")).rejects.toBeInstanceOf(ApiError);
    expect(handler).toHaveBeenCalled();
  });

  it("revokes the refresh token on logout and clears local tokens", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      mockResponse(200, { success: true, data: { token: "", refresh_token: "" }, error: null, meta: {} })
    );
    vi.stubGlobal("fetch", fetchMock);

    await revokeSession();

    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0];
    expect(String(url)).toMatch(/\/auth\/refresh$/);
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body as string)).toEqual({ refresh_token: "refresh-1", revoke: true });
    expect(getAccessToken()).toBeNull();
    expect(sessionStorage.getItem("wardex.access")).toBeNull();
    expect(sessionStorage.getItem("wardex.refresh")).toBeNull();
  });

  it("still clears local tokens when the revoke request fails", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("network down")));
    await revokeSession();
    expect(getAccessToken()).toBeNull();
    expect(sessionStorage.getItem("wardex.refresh")).toBeNull();
  });

  it("shows friendly message on 429", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        mockResponse(429, { success: false, data: null, error: { code: "RATE_LIMIT_EXCEEDED", message: "rate", fields: null }, meta: {} })
      )
    );
    try {
      await apiRequest("/services");
    } catch (e) {
      expect((e as ApiError).message).toContain("Too many requests");
    }
  });
});