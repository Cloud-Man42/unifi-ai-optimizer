import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { App } from "../App";
import type { ApiClient } from "../apiClient";

const defaultController = {
  id: "default",
  name: "Default UniFi Controller",
  base_url: "https://controller:8443",
  site: "default",
  verify_ssl: false,
  mock_mode: false,
  enabled: true,
  created_at: "2026-06-09T10:00:00Z",
  updated_at: "2026-06-09T10:00:00Z"
};

function makeClient(overrides: Partial<ApiClient> = {}): ApiClient {
  return {
    getHealth: vi.fn().mockResolvedValue({
      status: "ok",
      mock_mode: false,
      unifi_reachable: true
    }),
    listControllers: vi.fn().mockResolvedValue([defaultController]),
    addController: vi.fn(),
    updateController: vi.fn(),
    deleteController: vi.fn(),
    getControllerAccessPoints: vi.fn().mockResolvedValue({
      source: "live",
      count: 2,
      items: [
        {
          mac: "aa:bb:cc:11:22:01",
          name: "AP-Lobby",
          model: "U6-Pro",
          state: "connected",
          firmware: "7.0.80",
          platform_code: "UAP6",
          client_count: 12
        }
      ]
    }),
    analyzeController: vi.fn().mockResolvedValue({
      analyzed_at: "2026-06-09T10:00:00Z",
      source: "live",
      rules_evaluated: ["wide_2g_channel"],
      recommendations: [
        {
          id: "rec-1",
          rule_id: "wide_2g_channel",
          severity: "medium",
          affected_device: "AP-Conference",
          finding: "Wide 2.4 GHz channel",
          reasoning: "40 MHz on 2.4 GHz increases interference",
          recommended_action: "Set 2.4GHz to 20MHz",
          risk_level: "low",
          confidence_score: 0.9,
          approval_required: true,
          rollback_hint: "Restore previous width",
          evidence: { mac: "aa:bb:cc:11:22:02" },
          created_at: "2026-06-09T10:00:00Z"
        }
      ]
    }),
    analyzeAll: vi.fn(),
    proposeAction: vi.fn().mockResolvedValue({
      id: "proposal-1",
      recommendation_id: "rec-1",
      status: "pending_approval",
      controller_id: "default",
      action_type: "set_2g_channel_width_20",
      proposed_action: "Set 2.4GHz to 20MHz",
      affected_device: "AP-Storage",
      approval_required: true
    }),
    approveAction: vi.fn().mockResolvedValue({
      id: "proposal-1",
      recommendation_id: "rec-1",
      status: "approved",
      controller_id: "default",
      action_type: "set_2g_channel_width_20",
      proposed_action: "Set 2.4GHz to 20MHz",
      affected_device: "AP-Storage",
      approval_required: true
    }),
    executeAction: vi.fn().mockResolvedValue({
      status: "executed",
      message: "Action executed",
      proposal_id: "proposal-1",
      backup_id: "backup-1"
    }),
    rollbackAction: vi.fn().mockResolvedValue({
      status: "rolled_back",
      message: "Rollback applied",
      proposal_id: "proposal-1",
      backup_id: "backup-1"
    }),
    explainRecommendation: vi.fn().mockResolvedValue({
      recommendation_id: "rec-1",
      provider: "ollama",
      model: "qwen2.5:0.5b-instruct",
      explanation: "This AP needs operator attention before any change."
    }),
    getControllerMonitoring: vi.fn().mockResolvedValue({
      status: {
        enabled: true,
        interval_seconds: 60,
        max_samples: 120,
        last_poll_at: "2026-06-09T10:00:00Z",
        next_poll_at: "2026-06-09T10:01:00Z",
        controllers_tracked: 1
      },
      latest: {
        controller_id: "default",
        controller_name: "Default UniFi Controller",
        collected_at: "2026-06-09T10:00:00Z",
        total_clients: 12,
        connected_aps: 2,
        offline_aps: 1,
        total_aps: 3,
        avg_channel_util_pct: 45,
        max_channel_util_pct: 72,
        access_points: [
          {
            mac: "aa:bb:cc:dd:ee:01",
            name: "AP-Lobby",
            state: "connected",
            client_count: 8,
            radios: [{ band: "2.4GHz", channel: 6, utilization_pct: 72 }]
          }
        ]
      },
      history: []
    }),
    getControllerAIWatch: vi.fn().mockResolvedValue({
      status: {
        enabled: true,
        ai_enabled: true,
        active: true,
        interval_seconds: 300,
        max_samples: 48,
        include_monitoring_trend: true,
        trend_samples: 6,
        include_rule_findings: true,
        min_util_trigger: 0,
        offline_trigger: true,
        skip_if_unchanged: true,
        temperature: 0.2,
        max_tokens: 800,
        last_eval_at: "2026-06-09T10:05:00Z",
        next_eval_at: "2026-06-09T10:10:00Z",
        controllers_tracked: 1
      },
      latest: {
        id: "watch-1",
        controller_id: "default",
        controller_name: "Default UniFi Controller",
        evaluated_at: "2026-06-09T10:05:00Z",
        quality_score: 74,
        overall_status: "degraded",
        summary: "One offline AP and moderate channel utilization.",
        concerns: [
          {
            severity: "high",
            title: "Offline access point",
            detail: "AP-Storage is offline."
          }
        ],
        suggestions: ["Check PoE and uplink for AP-Storage."],
        provider: "ollama",
        model: "qwen2.5:0.5b-instruct",
        skipped: false,
        skip_reason: null,
        metrics_snapshot: {}
      },
      history: []
    }),
    getControllerFirmwareInventory: vi.fn().mockResolvedValue({
      controller_id: "default",
      source: "live",
      upgrade_available_count: 1,
      items: [
        {
          mac: "aa:bb:cc:11:22:01",
          name: "AP-Lobby",
          model: "U6-Pro",
          state: "connected",
          platform_code: "UAP6",
          installed_firmware: "7.0.80",
          latest_firmware: "7.0.80",
          download_url: "https://fw-download.ubnt.com/data/unifi-firmware/mock-uap6.bin",
          is_stale: false,
          lookup_error: null,
          upgrade_state: "up_to_date",
          can_upgrade: false
        },
        {
          mac: "aa:bb:cc:11:22:03",
          name: "AP-Warehouse",
          model: "U6-Mesh",
          state: "connected",
          platform_code: "UAM6",
          installed_firmware: "6.5.55",
          latest_firmware: "7.0.80",
          download_url: "https://fw-download.ubnt.com/data/unifi-firmware/mock-uam6.bin",
          is_stale: true,
          lookup_error: null,
          upgrade_state: "upgrade_available",
          can_upgrade: true
        }
      ]
    }),
    getAutoUpgradeStatus: vi.fn().mockResolvedValue({
      enabled: false,
      active: false,
      interval_seconds: 3600,
      actions_enabled: false,
      last_run_at: null,
      next_run_at: null,
      last_result: null,
      last_error: null
    }),
    getApSshAccessStatus: vi.fn().mockResolvedValue({
      controller_id: "default",
      site: "default",
      credentials_view_enabled: false,
      ssh_enabled: true,
      password_available: true,
      password_changed_since_last: false,
      username: "ubnt",
      last_fetch_at: "2026-06-09T10:00:00Z",
      password_hash_present: true
    }),
    getApSshAccess: vi.fn(),
    upgradeSelectedFirmware: vi.fn(),
    setAutoUpgradeMode: vi.fn(),
    ...overrides
  } as unknown as ApiClient;
}

describe("App", () => {
  it("shows a simple guided layout with WLC, inventory, and performance suggestions", async () => {
    const client = makeClient();

    render(<App client={client} />);

    expect(await screen.findByText("1")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Select WLC" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Add more WLCs" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Suggestions for better performance" })).toBeInTheDocument();
    expect(await screen.findByText("live data")).toBeInTheDocument();
    expect(await screen.findByRole("heading", { name: "Access point inventory" })).toBeInTheDocument();
    expect(screen.getByLabelText("Auto upgrade mode")).toBeInTheDocument();
    expect(screen.getByText("Upgrade available")).toBeInTheDocument();
    expect(screen.getByText("Set 2.4GHz to 20MHz")).toBeInTheDocument();
    expect(screen.getAllByText("AP-Lobby").length).toBeGreaterThan(0);
    expect(screen.getByText("U6-Pro")).toBeInTheDocument();
    expect(screen.getByText(/Requires approval before change/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "AI explanation" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Propose action" })).toBeInTheDocument();
  });

  it("adds a WLC using clear English form labels", async () => {
    const branchController = { ...defaultController, id: "branch", name: "Branch WLC" };
    const client = makeClient({
      listControllers: vi
        .fn()
        .mockResolvedValueOnce([defaultController])
        .mockResolvedValueOnce([defaultController, branchController]),
      addController: vi.fn().mockResolvedValue(branchController)
    });
    const user = userEvent.setup();

    render(<App client={client} />);

    await screen.findByRole("button", { name: /Default UniFi Controller/ });
    await user.type(screen.getByLabelText("WLC name"), "Branch WLC");
    await user.clear(screen.getByLabelText("Controller URL"));
    await user.type(screen.getByLabelText("Controller URL"), "https://branch:8443");
    await user.type(screen.getByLabelText("Username"), "admin");
    await user.type(screen.getByLabelText("Password"), "secret");
    await user.click(screen.getByRole("button", { name: "Add WLC" }));

    await waitFor(() => expect(client.addController).toHaveBeenCalled());
    expect(client.addController).toHaveBeenCalledWith(
      expect.objectContaining({
        name: "Branch WLC",
        base_url: "https://branch:8443",
        username: "admin",
        password: "secret"
      })
    );
    expect(await screen.findByRole("button", { name: /Branch WLC/ })).toBeInTheDocument();
  });

  it("edits a saved WLC without requiring credentials again", async () => {
    const branchController = { ...defaultController, id: "branch", name: "Branch WLC" };
    const updatedController = { ...branchController, name: "Updated Branch", base_url: "https://updated:8443" };
    const client = makeClient({
      listControllers: vi
        .fn()
        .mockResolvedValueOnce([defaultController, branchController])
        .mockResolvedValueOnce([defaultController, updatedController]),
      updateController: vi.fn().mockResolvedValue(updatedController)
    });
    const user = userEvent.setup();

    render(<App client={client} />);

    await screen.findByRole("button", { name: /Branch WLC/ });
    await user.click(screen.getByRole("button", { name: "Edit" }));
    await user.clear(screen.getByLabelText("WLC name"));
    await user.type(screen.getByLabelText("WLC name"), "Updated Branch");
    await user.clear(screen.getByLabelText("Controller URL"));
    await user.type(screen.getByLabelText("Controller URL"), "https://updated:8443");
    await user.click(screen.getByRole("button", { name: "Save WLC" }));

    await waitFor(() => expect(client.updateController).toHaveBeenCalled());
    expect(client.updateController).toHaveBeenCalledWith(
      "branch",
      expect.objectContaining({
        name: "Updated Branch",
        base_url: "https://updated:8443"
      })
    );
    expect(client.updateController).toHaveBeenCalledWith(
      "branch",
      expect.not.objectContaining({
        username: expect.any(String),
        password: expect.any(String)
      })
    );
  });

  it("deletes a saved WLC after confirmation", async () => {
    const branchController = { ...defaultController, id: "branch", name: "Branch WLC" };
    const client = makeClient({
      listControllers: vi
        .fn()
        .mockResolvedValueOnce([defaultController, branchController])
        .mockResolvedValueOnce([defaultController]),
      deleteController: vi.fn().mockResolvedValue(undefined)
    });
    const confirm = vi.spyOn(globalThis, "confirm").mockReturnValue(true);
    const user = userEvent.setup();

    try {
      render(<App client={client} />);

      await screen.findByRole("button", { name: /Branch WLC/ });
      await user.click(screen.getByRole("button", { name: "Delete" }));

      await waitFor(() => expect(client.deleteController).toHaveBeenCalledWith("branch"));
      expect(confirm).toHaveBeenCalledWith(expect.stringContaining("Delete Branch WLC?"));
    } finally {
      confirm.mockRestore();
    }
  });

  it("does not render a language selector", async () => {
    const client = makeClient();

    render(<App client={client} />);

    await screen.findByRole("heading", { name: "Select WLC" });
    expect(screen.queryByLabelText("Language")).not.toBeInTheDocument();
  });

  it("does not render Swedish UI copy", async () => {
    const branchController = { ...defaultController, id: "branch", name: "Branch WLC" };
    const client = makeClient({
      listControllers: vi
        .fn()
        .mockResolvedValueOnce([defaultController])
        .mockResolvedValueOnce([defaultController, branchController]),
      addController: vi.fn().mockResolvedValue(branchController)
    });
    const user = userEvent.setup();

    render(<App client={client} />);

    await screen.findByRole("heading", { name: "Select WLC" });
    expect(screen.queryByText("Välj WLC")).not.toBeInTheDocument();
    expect(screen.queryByText("Lägg till fler WLC:er")).not.toBeInTheDocument();

    await user.type(screen.getByLabelText("WLC name"), "Branch WLC");
    await user.clear(screen.getByLabelText("Controller URL"));
    await user.type(screen.getByLabelText("Controller URL"), "https://branch:8443");
    await user.type(screen.getByLabelText("Username"), "admin");
    await user.type(screen.getByLabelText("Password"), "secret");
    await user.click(screen.getByRole("button", { name: "Add WLC" }));

    await waitFor(() => expect(client.addController).toHaveBeenCalled());
    expect(client.addController).toHaveBeenCalledWith(
      expect.objectContaining({
        name: "Branch WLC",
        base_url: "https://branch:8443",
        username: "admin",
        password: "secret"
      })
    );
  });

  it("renders controller errors in plain language", async () => {
    const client = makeClient({
      getControllerAccessPoints: vi.fn().mockRejectedValue(new Error("controller unavailable"))
    });

    render(<App client={client} />);

    expect(await screen.findByRole("alert")).toHaveTextContent("controller unavailable");
  });

  it("walks through propose approve execute and rollback", async () => {
    const client = makeClient();
    const user = userEvent.setup();

    render(<App client={client} />);

    await screen.findByRole("heading", { name: "Wide 2.4 GHz channel" });
    await user.click(screen.getByRole("button", { name: "Propose action" }));
    await user.click(await screen.findByRole("button", { name: "Approve" }));
    await user.click(await screen.findByRole("button", { name: "Run change" }));
    await user.click(await screen.findByRole("button", { name: "Rollback" }));

    expect(client.proposeAction).toHaveBeenCalledWith("rec-1", "default", "wide_2g_channel", {
      mac: "aa:bb:cc:11:22:02"
    });
    expect(client.approveAction).toHaveBeenCalledWith("proposal-1");
    expect(client.executeAction).toHaveBeenCalledWith("proposal-1");
    expect(client.rollbackAction).toHaveBeenCalledWith("proposal-1");
  });

  it("shows a local AI explanation for a recommendation", async () => {
    const client = makeClient();
    const user = userEvent.setup();

    render(<App client={client} />);

    await screen.findByRole("heading", { name: "Wide 2.4 GHz channel" });
    await user.click(screen.getByRole("button", { name: "AI explanation" }));

    expect(client.explainRecommendation).toHaveBeenCalledWith("rec-1");
    expect(await screen.findByText("Local AI guidance")).toBeInTheDocument();
    expect(screen.getByText("This AP needs operator attention before any change.")).toBeInTheDocument();
    expect(screen.getByText("ollama / qwen2.5:0.5b-instruct")).toBeInTheDocument();
  });

  it("shows live monitoring metrics for the selected WLC", async () => {
    const client = makeClient();

    render(<App client={client} />);

    const monitoringRegion = await screen.findByRole("region", { name: "Live monitoring" });
    expect(await within(monitoringRegion).findByText("AP-Lobby")).toBeInTheDocument();
    expect(screen.getAllByText("72%").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Avg channel util").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Peak channel util").length).toBeGreaterThan(0);
  });

  it("shows continuous AI quality watch for the selected WLC", async () => {
    const client = makeClient();

    render(<App client={client} />);

    expect(await screen.findByRole("region", { name: "AI quality watch" })).toBeInTheDocument();
    expect(await screen.findByText("One offline AP and moderate channel utilization.")).toBeInTheDocument();
    expect(screen.getByText("Offline access point")).toBeInTheDocument();
    expect(screen.getAllByText("Quality score").length).toBeGreaterThan(0);
  });
});
