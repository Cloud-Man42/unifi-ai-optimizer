import { useMemo, useState } from "react";

import type { ApiClient } from "../apiClient";
import type {
  ApFirmwareInventoryItem,
  ApSshAccessStatus,
  ApSshInventoryResponse,
  AutoUpgradeStatus,
  BulkFirmwareUpgradeResponse
} from "../types";

const upgradeStateLabels: Record<ApFirmwareInventoryItem["upgrade_state"], string> = {
  up_to_date: "Up to date",
  upgrade_available: "Upgrade available",
  offline: "Offline",
  unknown_model: "Unknown model",
  unsupported: "Unsupported"
};

interface FirmwareInventoryPanelProps {
  client: ApiClient;
  controllerId: string;
  items: ApFirmwareInventoryItem[];
  autoUpgrade: AutoUpgradeStatus | null;
  sshAccess: ApSshInventoryResponse | null;
  sshStatus: ApSshAccessStatus | null;
  actionsEnabled: boolean;
  onInventoryRefresh: () => Promise<void>;
  onAutoUpgradeChange: (status: AutoUpgradeStatus) => void;
  text: {
    apInventoryTitle: string;
    apInventorySubtitle: string;
    apModel: string;
    apFirmware: string;
    apPlatform: string;
    apState: string;
    apIp: string;
    sshUser: string;
    sshPassword: string;
    showPassword: string;
    hidePassword: string;
    copyPassword: string;
    firmwareStatus: string;
    latestFirmware: string;
    selectAllUpgradable: string;
    upgradeSelected: string;
    upgradeAp: string;
    autoUpgradeMode: string;
    autoUpgradeHelp: string;
    autoUpgradeActive: string;
    autoUpgradeRequiresActions: string;
    firmwareUpgradeWarning: string;
    sshSiteWideHelp: string;
    sshPasswordChanged: string;
    sshPasswordUnavailable: string;
    sshCredentialsDisabled: string;
  };
}

export function FirmwareInventoryPanel({
  client,
  controllerId,
  items,
  autoUpgrade,
  sshAccess,
  sshStatus,
  actionsEnabled,
  onInventoryRefresh,
  onAutoUpgradeChange,
  text
}: FirmwareInventoryPanelProps) {
  const [selectedMacs, setSelectedMacs] = useState<Set<string>>(new Set());
  const [isUpgrading, setIsUpgrading] = useState(false);
  const [isTogglingAuto, setIsTogglingAuto] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [revealedPassword, setRevealedPassword] = useState(false);

  const sshByMac = useMemo(() => {
    const map = new Map<string, ApSshInventoryResponse["items"][number]>();
    for (const entry of sshAccess?.items ?? []) {
      map.set(entry.mac.toLowerCase(), entry);
    }
    return map;
  }, [sshAccess]);

  const sitePassword = sshAccess?.site_credentials.password ?? null;
  const siteUsername = sshAccess?.site_credentials.username ?? sshStatus?.username ?? null;
  const credentialsEnabled = sshStatus?.credentials_view_enabled ?? false;
  const passwordAvailable =
    sshAccess?.site_credentials.password_available ?? sshStatus?.password_available ?? false;

  const upgradableItems = useMemo(
    () => items.filter((item) => item.can_upgrade),
    [items]
  );

  const allUpgradableSelected =
    upgradableItems.length > 0 && upgradableItems.every((item) => selectedMacs.has(item.mac));

  function toggleMac(mac: string, checked: boolean) {
    setSelectedMacs((current) => {
      const next = new Set(current);
      if (checked) {
        next.add(mac);
      } else {
        next.delete(mac);
      }
      return next;
    });
  }

  function toggleSelectAll(checked: boolean) {
    if (!checked) {
      setSelectedMacs(new Set());
      return;
    }
    setSelectedMacs(new Set(upgradableItems.map((item) => item.mac)));
  }

  async function upgradeMacs(macs: string[]) {
    if (macs.length === 0) {
      return;
    }
    setIsUpgrading(true);
    setError(null);
    setMessage(null);
    try {
      const result = await client.upgradeSelectedFirmware(controllerId, macs);
      setMessage(formatUpgradeResult(result));
      setSelectedMacs(new Set());
      await onInventoryRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Firmware upgrade failed");
    } finally {
      setIsUpgrading(false);
    }
  }

  async function toggleAutoUpgrade(enabled: boolean) {
    setIsTogglingAuto(true);
    setError(null);
    try {
      const status = await client.setAutoUpgradeMode(enabled);
      onAutoUpgradeChange(status);
      setMessage(enabled ? "Auto upgrade mode enabled" : "Auto upgrade mode disabled");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update auto upgrade mode");
    } finally {
      setIsTogglingAuto(false);
    }
  }

  async function copySitePassword() {
    if (!sitePassword) {
      return;
    }
    await navigator.clipboard.writeText(sitePassword);
    setMessage("SSH password copied to clipboard");
  }

  return (
    <section className="card firmware-panel" aria-label={text.apInventoryTitle}>
      <div className="firmware-panel-header">
        <div>
          <h2>{text.apInventoryTitle}</h2>
          <p>{text.apInventorySubtitle}</p>
        </div>
        <div className="firmware-panel-actions">
          <label className="auto-upgrade-toggle">
            <input
              type="checkbox"
              checked={Boolean(autoUpgrade?.enabled)}
              disabled={!actionsEnabled || isTogglingAuto}
              onChange={(event) => void toggleAutoUpgrade(event.target.checked)}
            />
            <span>{text.autoUpgradeMode}</span>
          </label>
          <button
            type="button"
            disabled={isUpgrading || selectedMacs.size === 0 || !actionsEnabled}
            onClick={() => void upgradeMacs([...selectedMacs])}
          >
            {text.upgradeSelected} ({selectedMacs.size})
          </button>
        </div>
      </div>

      <p className="helper">{text.autoUpgradeHelp}</p>
      <p className="helper">{text.sshSiteWideHelp}</p>
      {autoUpgrade?.enabled ? (
        <p className="helper">
          {text.autoUpgradeActive}
          {autoUpgrade.next_run_at ? ` Next run: ${new Date(autoUpgrade.next_run_at).toLocaleString()}.` : ""}
        </p>
      ) : null}
      {!credentialsEnabled ? (
        <p className="notice warning">{text.sshCredentialsDisabled}</p>
      ) : null}
      {sshAccess?.password_changed_since_last || sshStatus?.password_changed_since_last ? (
        <p className="notice warning">{text.sshPasswordChanged}</p>
      ) : null}
      {credentialsEnabled && !passwordAvailable ? (
        <p className="notice warning">{text.sshPasswordUnavailable}</p>
      ) : null}
      {!actionsEnabled ? <p className="notice warning">{text.autoUpgradeRequiresActions}</p> : null}
      <p className="notice warning">{text.firmwareUpgradeWarning}</p>
      {message ? <p className="notice success">{message}</p> : null}
      {error ? <p className="notice error">{error}</p> : null}

      {credentialsEnabled && siteUsername ? (
        <div className="ssh-site-summary">
          <span>
            {text.sshUser}: <strong>{siteUsername}</strong>
          </span>
          {sitePassword ? (
            <span className="ssh-password-field">
              {text.sshPassword}: <code>{revealedPassword ? sitePassword : "••••••••"}</code>
              <button type="button" onClick={() => setRevealedPassword((current) => !current)}>
                {revealedPassword ? text.hidePassword : text.showPassword}
              </button>
              <button type="button" onClick={() => void copySitePassword()}>
                {text.copyPassword}
              </button>
            </span>
          ) : null}
        </div>
      ) : null}

      <div className="table-wrap">
        <table className="inventory-table">
          <thead>
            <tr>
              <th>
                <input
                  type="checkbox"
                  checked={allUpgradableSelected}
                  disabled={upgradableItems.length === 0 || !actionsEnabled}
                  onChange={(event) => toggleSelectAll(event.target.checked)}
                  aria-label={text.selectAllUpgradable}
                />
              </th>
              <th>Name</th>
              <th>{text.apIp}</th>
              <th>{text.apModel}</th>
              <th>{text.apPlatform}</th>
              <th>{text.apFirmware}</th>
              <th>{text.latestFirmware}</th>
              <th>{text.firmwareStatus}</th>
              <th>{text.apState}</th>
              <th>{text.sshUser}</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {items.map((ap) => {
              const sshItem = sshByMac.get(ap.mac.toLowerCase());
              const ip = sshItem?.ip ?? ap.ip ?? "-";
              const username = sshItem?.ssh_username ?? siteUsername ?? "-";
              return (
                <tr key={ap.mac} className={ap.can_upgrade ? "upgrade-available" : undefined}>
                  <td>
                    <input
                      type="checkbox"
                      checked={selectedMacs.has(ap.mac)}
                      disabled={!ap.can_upgrade || !actionsEnabled}
                      onChange={(event) => toggleMac(ap.mac, event.target.checked)}
                      aria-label={`Select ${ap.name}`}
                    />
                  </td>
                  <td>{ap.name}</td>
                  <td>{ip}</td>
                  <td>{ap.model}</td>
                  <td>{ap.platform_code ?? "-"}</td>
                  <td>{ap.installed_firmware}</td>
                  <td>{ap.latest_firmware ?? "-"}</td>
                  <td>
                    <span className={`badge firmware-${ap.upgrade_state}`}>
                      {upgradeStateLabels[ap.upgrade_state]}
                    </span>
                  </td>
                  <td>{ap.state}</td>
                  <td>{username}</td>
                  <td>
                    {ap.can_upgrade ? (
                      <button
                        type="button"
                        disabled={isUpgrading || !actionsEnabled}
                        onClick={() => void upgradeMacs([ap.mac])}
                      >
                        {text.upgradeAp}
                      </button>
                    ) : null}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function formatUpgradeResult(result: BulkFirmwareUpgradeResponse): string {
  if (result.succeeded === result.requested) {
    return `Upgraded ${result.succeeded} access point(s).`;
  }
  const failed = result.results.filter((item) => item.status !== "executed");
  const details = failed.map((item) => `${item.name}: ${item.message}`).join("; ");
  return `Upgraded ${result.succeeded}/${result.requested}. Failures: ${details}`;
}
