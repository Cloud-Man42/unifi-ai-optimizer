import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { ApiClient } from "../../apiClient";
import { FirmwareInventoryPanel } from "../FirmwareInventoryPanel";
import type {
  ApFirmwareInventoryItem,
  ApSshAccessStatus,
  ApSshInventoryResponse,
  AutoUpgradeStatus
} from "../../types";

const items: ApFirmwareInventoryItem[] = [
  {
    mac: "aa:bb:cc:11:22:01",
    name: "AP-Lobby",
    model: "U6-Pro",
    state: "connected",
    platform_code: "UAP6",
    installed_firmware: "7.0.80",
    ip: "10.250.0.101",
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
    ip: "10.250.0.103",
    latest_firmware: "7.0.80",
    download_url: "https://fw-download.ubnt.com/data/unifi-firmware/mock-uam6.bin",
    is_stale: true,
    lookup_error: null,
    upgrade_state: "upgrade_available",
    can_upgrade: true
  }
];

const autoUpgrade: AutoUpgradeStatus = {
  enabled: false,
  active: false,
  interval_seconds: 3600,
  actions_enabled: true,
  last_run_at: null,
  next_run_at: null,
  last_result: null,
  last_error: null
};

const sshAccess: ApSshInventoryResponse = {
  controller_id: "default",
  site: "default",
  source: "mock",
  credentials_view_enabled: true,
  password_changed_since_last: false,
  site_credentials: {
    ssh_enabled: true,
    password_auth_enabled: true,
    username: "ubnt",
    password: "mock-device-ssh-password",
    password_available: true,
    password_hash: "hash",
    fetched_at: "2026-06-22T10:00:00Z"
  },
  items: items.map((item) => ({
    mac: item.mac,
    name: item.name,
    model: item.model,
    state: item.state,
    ip: item.ip,
    ssh_username: "ubnt",
    ssh_password: "mock-device-ssh-password",
    password_available: true,
    ssh_enabled: true
  }))
};

const sshStatus: ApSshAccessStatus = {
  controller_id: "default",
  site: "default",
  credentials_view_enabled: true,
  ssh_enabled: true,
  password_available: true,
  password_changed_since_last: false,
  username: "ubnt",
  last_fetch_at: "2026-06-22T10:00:00Z",
  password_hash_present: true
};

const text = {
  apInventoryTitle: "Access point inventory",
  apInventorySubtitle: "Firmware status per AP",
  apModel: "Model",
  apFirmware: "Firmware",
  apPlatform: "Platform",
  apState: "State",
  apIp: "IP",
  sshUser: "SSH user",
  sshPassword: "SSH password",
  showPassword: "Show password",
  hidePassword: "Hide password",
  copyPassword: "Copy password",
  firmwareStatus: "Firmware status",
  latestFirmware: "Latest",
  selectAllUpgradable: "Select all upgradable access points",
  upgradeSelected: "Upgrade selected",
  upgradeAp: "Upgrade",
  autoUpgradeMode: "Auto upgrade mode",
  autoUpgradeHelp: "Select access points below or enable auto upgrade.",
  autoUpgradeActive: "Auto upgrade is active.",
  autoUpgradeRequiresActions: "Firmware upgrades require ACTIONS_ENABLED=true on the server.",
  firmwareUpgradeWarning: "Firmware upgrades may reboot access points.",
  sshSiteWideHelp: "SSH credentials are shared per WLC site.",
  sshPasswordChanged: "SSH password changed on WLC.",
  sshPasswordUnavailable: "WLC did not return SSH password.",
  sshCredentialsDisabled: "SSH credential viewing is disabled."
};

function makeClient(overrides: Partial<ApiClient> = {}): ApiClient {
  return {
    upgradeSelectedFirmware: vi.fn().mockResolvedValue({
      controller_id: "default",
      requested: 1,
      succeeded: 1,
      failed: 0,
      results: [
        {
          mac: "aa:bb:cc:11:22:03",
          name: "AP-Warehouse",
          status: "executed",
          message: "Firmware upgrade completed",
          proposal_id: "proposal-fw"
        }
      ]
    }),
    setAutoUpgradeMode: vi.fn().mockResolvedValue({
      ...autoUpgrade,
      enabled: true,
      active: true
    }),
    ...overrides
  } as unknown as ApiClient;
}

describe("FirmwareInventoryPanel", () => {
  it("renders firmware status and allows upgrading a selected AP", async () => {
    const client = makeClient();
    const onInventoryRefresh = vi.fn().mockResolvedValue(undefined);
    const onAutoUpgradeChange = vi.fn();
    const user = userEvent.setup();

    render(
      <FirmwareInventoryPanel
        client={client}
        controllerId="default"
        items={items}
        autoUpgrade={autoUpgrade}
        sshAccess={sshAccess}
        sshStatus={sshStatus}
        actionsEnabled
        onInventoryRefresh={onInventoryRefresh}
        onAutoUpgradeChange={onAutoUpgradeChange}
        text={text}
      />
    );

    expect(screen.getByText("Upgrade available")).toBeInTheDocument();
    expect(screen.getByText("10.250.0.103")).toBeInTheDocument();

    await user.click(screen.getByLabelText("Select AP-Warehouse"));
    await user.click(screen.getByRole("button", { name: "Upgrade selected (1)" }));

    await waitFor(() => expect(client.upgradeSelectedFirmware).toHaveBeenCalledWith("default", ["aa:bb:cc:11:22:03"]));
    expect(onInventoryRefresh).toHaveBeenCalled();
  });

  it("reveals the site SSH password on demand", async () => {
    const user = userEvent.setup();

    render(
      <FirmwareInventoryPanel
        client={makeClient()}
        controllerId="default"
        items={items}
        autoUpgrade={autoUpgrade}
        sshAccess={sshAccess}
        sshStatus={sshStatus}
        actionsEnabled
        onInventoryRefresh={vi.fn()}
        onAutoUpgradeChange={vi.fn()}
        text={text}
      />
    );

    expect(screen.queryByText("mock-device-ssh-password")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Show password" }));
    expect(screen.getByText("mock-device-ssh-password")).toBeInTheDocument();
  });

  it("shows credentials disabled notice when viewing is off", () => {
    render(
      <FirmwareInventoryPanel
        client={makeClient()}
        controllerId="default"
        items={items}
        autoUpgrade={autoUpgrade}
        sshAccess={null}
        sshStatus={{ ...sshStatus, credentials_view_enabled: false }}
        actionsEnabled
        onInventoryRefresh={vi.fn()}
        onAutoUpgradeChange={vi.fn()}
        text={text}
      />
    );

    expect(screen.getByText(text.sshCredentialsDisabled)).toBeInTheDocument();
  });

  it("disables upgrade controls when actions are disabled", () => {
    render(
      <FirmwareInventoryPanel
        client={makeClient()}
        controllerId="default"
        items={items}
        autoUpgrade={{ ...autoUpgrade, actions_enabled: false }}
        sshAccess={null}
        sshStatus={{ ...sshStatus, credentials_view_enabled: false }}
        actionsEnabled={false}
        onInventoryRefresh={vi.fn()}
        onAutoUpgradeChange={vi.fn()}
        text={text}
      />
    );

    expect(screen.getByLabelText("Select AP-Warehouse")).toBeDisabled();
    expect(screen.getByRole("button", { name: "Upgrade selected (0)" })).toBeDisabled();
    expect(screen.getByLabelText("Auto upgrade mode")).toBeDisabled();
    expect(screen.getByText(text.autoUpgradeRequiresActions)).toBeInTheDocument();
  });
});
