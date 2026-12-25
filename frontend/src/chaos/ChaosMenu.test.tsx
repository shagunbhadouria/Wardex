import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { ChaosMenu } from "./ChaosMenu";

vi.mock("../shared/api/client", () => ({
  apiRequest: vi.fn().mockResolvedValue({}),
}));

afterEach(cleanup);

describe("ChaosMenu", () => {
  it("closes when a scenario is chosen", async () => {
    render(<ChaosMenu services={[{ id: "s1", name: "api" }]} selectedServiceId="s1" />);
    fireEvent.click(screen.getByText("Chaos"));
    expect(screen.getByText("High error rate")).toBeTruthy();
    await act(async () => {
      fireEvent.click(screen.getByText("High error rate"));
    });
    expect(screen.queryByText("Memory leak")).toBeNull();
  });

  it("closes when the incident panel opens", () => {
    const { rerender } = render(
      <ChaosMenu services={[]} selectedServiceId={null} incidentPanelOpen={false} />
    );
    fireEvent.click(screen.getByText("Chaos"));
    expect(screen.getByText("Memory leak")).toBeTruthy();
    rerender(<ChaosMenu services={[]} selectedServiceId={null} incidentPanelOpen />);
    expect(screen.queryByText("Memory leak")).toBeNull();
  });
});
