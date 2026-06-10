import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { HealthCard } from "../HealthCard";

describe("HealthCard", () => {
  it("renders loading state before health is resolved", () => {
    render(<HealthCard loadHealth={() => new Promise(() => undefined)} />);

    expect(screen.getByLabelText("Application health")).toHaveTextContent("Loading health...");
  });

  it("renders healthy mock mode status", async () => {
    render(
      <HealthCard
        loadHealth={async () => ({
          status: "ok",
          mock_mode: true,
          unifi_reachable: true
        })}
      />
    );

    expect(await screen.findByText("Status: ok")).toBeInTheDocument();
    expect(screen.getByText("Mode: Mock")).toBeInTheDocument();
    expect(screen.getByText("UniFi: Reachable")).toBeInTheDocument();
  });

  it("renders unavailable UniFi state in live mode", async () => {
    render(
      <HealthCard
        loadHealth={async () => ({
          status: "degraded",
          mock_mode: false,
          unifi_reachable: false
        })}
      />
    );

    expect(await screen.findByText("Status: degraded")).toBeInTheDocument();
    expect(screen.getByText("Mode: Live")).toBeInTheDocument();
    expect(screen.getByText("UniFi: Unavailable")).toBeInTheDocument();
  });

  it("renders error state when health request fails", async () => {
    render(<HealthCard loadHealth={async () => Promise.reject(new Error("API unavailable"))} />);

    expect(await screen.findByRole("alert")).toHaveTextContent("API unavailable");
    expect(screen.getByRole("button", { name: "Retry" })).toBeInTheDocument();
  });

  it("retries after an error and renders the recovered state", async () => {
    const loadHealth = vi
      .fn()
      .mockRejectedValueOnce(new Error("temporary failure"))
      .mockResolvedValueOnce({
        status: "ok",
        mock_mode: true,
        unifi_reachable: true
      });
    const user = userEvent.setup();

    render(<HealthCard loadHealth={loadHealth} />);

    expect(await screen.findByRole("alert")).toHaveTextContent("temporary failure");
    await user.click(screen.getByRole("button", { name: "Retry" }));

    await waitFor(() => expect(loadHealth).toHaveBeenCalledTimes(2));
    expect(await screen.findByText("Status: ok")).toBeInTheDocument();
  });
});
