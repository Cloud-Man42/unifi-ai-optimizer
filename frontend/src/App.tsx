import { FormEvent, useEffect, useMemo, useState } from "react";

import { ApiClient, ApiError } from "./apiClient";
import { actionTypeForRule, canProposeAction } from "./actionTypes";
import { FirmwareInventoryPanel } from "./components/FirmwareInventoryPanel";
import { AIWatchPanel } from "./components/AIWatchPanel";
import { MonitoringPanel } from "./components/MonitoringPanel";
import type {
  AccessPoint,
  ApFirmwareInventoryItem,
  ApSshAccessStatus,
  ApSshInventoryResponse,
  AutoUpgradeStatus,
  AIExplanation,
  ActionProposal,
  AnalysisResult,
  Controller,
  ControllerAIWatchResponse,
  ControllerCreateRequest,
  ControllerMonitoringResponse,
  InventoryResponse,
  Recommendation
} from "./types";

interface AppProps {
  client?: ApiClient;
}

const defaultForm: ControllerCreateRequest = {
  name: "",
  base_url: "https://",
  username: "",
  password: "",
  site: "default",
  verify_ssl: false,
  mock_mode: false,
  enabled: true
};

const severityLabels: Record<Recommendation["severity"], string> = {
  critical: "Critical",
  high: "High",
  medium: "Medium",
  low: "Low"
};

const text = {
  eyebrow: "Read-only. No changes without approval.",
  heroCopy: "A simple tool for viewing WLCs, finding bottlenecks, and getting clear suggestions for better WiFi performance.",
  refreshAnalysis: "Refresh analysis",
  summaryLabel: "Quick overview",
  controllers: "WLCs",
  allControllers: "All registered controllers",
  aps: "APs",
  selectWlc: "Select WLC",
  criticalFindings: "Critical findings",
  checkFirst: "Check these first",
  highPriority: "High priority",
  performanceLikely: "Performance impact likely",
  chooseWlcTitle: "Select WLC",
  chooseWlcSubtitle: "Click the controller you want to optimize.",
  selectedWlc: "Selected WLC",
  noWlc: "No WLC found.",
  addWlcTitle: "Add more WLCs",
  addWlcSubtitle: "Enter the controller URL and account. Passwords are not shown after saving.",
  addWlcForm: "Add WLC form",
  wlcName: "WLC name",
  wlcPlaceholder: "Example: Gothenburg office",
  username: "Username",
  password: "Password",
  verifySsl: "Verify SSL certificate",
  addAsMock: "Add as mock/test WLC",
  addWlc: "Add WLC",
  saveWlc: "Save WLC",
  cancelEdit: "Cancel edit",
  edit: "Edit",
  delete: "Delete",
  cannotEditDefault: "Default WLC is configured on the server and cannot be edited here.",
  deleteConfirm: (name: string) => `Delete ${name}? This removes only the saved controller entry, not the UniFi controller itself.`,
  recommendationsLabel: "Suggestions for better performance",
  recommendationsTitle: "Suggestions for better performance",
  recommendationsSubtitle: "Prioritized, explained, and traceable. Nothing runs automatically.",
  analyzing: "Analyzing...",
  runAnalysis: "Run analysis",
  loading: "Fetching APs and analyzing the radio environment...",
  emptyTitle: "No suggestions yet",
  emptyText: "Select a WLC or click “Run analysis” to see recommendations.",
  why: "Why?",
  proposedAction: "Suggested action",
  riskRollback: "Risk / rollback",
  risk: "Risk",
  affects: "Affects",
  confidence: "confidence",
  approvalRequired: "Requires approval before change.",
  approvalNotRequired: "Can be executed without approval.",
  proposeAction: "Propose action",
  approve: "Approve",
  execute: "Run change",
  rollback: "Rollback",
  status: "Status",
  controllerAdded: (name: string) => `${name} was added. The password is stored only on the server and is not shown in the UI.`,
  controllerUpdated: (name: string) => `${name} was updated.`,
  controllerDeleted: (name: string) => `${name} was deleted from the local registry.`,
  proposalCreated: "Action proposal created. Review and approve it before running.",
  proposalApproved: "The proposal is approved. You can now run the change.",
  actionExecuted: "The change has run. Backup exists and rollback is available.",
  rollbackDone: "Rollback has been applied from backup.",
  aiExplain: "AI explanation",
  aiExplaining: "Asking AI...",
  aiHeading: "Local AI guidance",
  unknownError: "Unknown error",
  monitoringTitle: "Live monitoring",
  monitoringSubtitle: "AP status, client count, and channel utilization update automatically in the background.",
  monitoringLastUpdated: "Last updated",
  monitoringRefreshEvery: (seconds: number) => `Auto-refresh every ${seconds}s`,
  monitoringWaiting: "Loading live metrics...",
  monitoringDisabled: "Background monitoring is disabled on the server (MONITORING_ENABLED=false).",
  monitoringTotalClients: "Wireless clients",
  monitoringConnectedAps: "Connected APs",
  monitoringOfflineAps: "Offline APs",
  monitoringAvgUtil: "Avg channel util",
  monitoringMaxUtil: "Peak channel util",
  monitoringApName: "Access point",
  monitoringApStatus: "Status",
  monitoringClients: "Clients",
  monitoringUtilization: "Channel utilization",
  monitoringNoData: "No monitoring data yet. The server polls every minute by default.",
  monitoringPollError: "Unable to load monitoring data",
  monitoringStatusConnected: "Connected",
  monitoringStatusOffline: "Offline",
  monitoringStatusUnknown: "Unknown",
  monitoringUtilHelp: "Live channel airtime from the controller",
  aiWatchTitle: "AI quality watch",
  aiWatchSubtitle: "Local AI continuously reviews monitoring trends and rule findings for WiFi quality.",
  aiWatchWaiting: "Loading AI quality assessment...",
  aiWatchDisabledAi: "AI is disabled on the server. Set AI_ENABLED=true and configure a local provider.",
  aiWatchDisabledWatch: "Continuous AI quality watch is disabled. Set AI_WATCH_ENABLED=true in server config.",
  aiWatchInactive: "AI quality watch is configured but inactive.",
  aiWatchLastEvaluated: "Last evaluated",
  aiWatchRefreshEvery: (seconds: number) => `AI re-evaluates every ${seconds}s`,
  aiWatchQualityScore: "Quality score",
  aiWatchOverallStatus: "Overall status",
  aiWatchSummary: "Summary",
  aiWatchConcerns: "Concerns",
  aiWatchSuggestions: "Suggested next steps",
  aiWatchNoData: "No AI quality assessment yet. The server evaluates on its configured interval.",
  aiWatchSkipped: "Evaluation skipped",
  aiWatchError: "AI evaluation failed",
  aiWatchStatusGood: "Good",
  aiWatchStatusDegraded: "Degraded",
  aiWatchStatusCritical: "Critical",
  aiWatchStatusUnknown: "Unknown",
  aiWatchConfigTrend: "Monitoring trend",
  aiWatchConfigRules: "Rule findings",
  aiWatchConfigTrigger: "Evaluate when",
  apInventoryTitle: "Access point inventory",
  apInventorySubtitle: "Model and firmware versions detected from the controller.",
  apModel: "Model",
  apFirmware: "Firmware",
  apPlatform: "Platform",
  apState: "State",
  firmwareStatus: "Firmware status",
  latestFirmware: "Latest",
  selectAllUpgradable: "Select all upgradable access points",
  upgradeSelected: "Upgrade selected",
  upgradeAp: "Upgrade",
  autoUpgradeMode: "Auto upgrade mode",
  autoUpgradeHelp:
    "Select access points below or enable auto upgrade to keep firmware current during maintenance windows.",
  autoUpgradeActive: "Auto upgrade is active and upgrades one eligible AP per controller per cycle.",
  autoUpgradeRequiresActions: "Firmware upgrades require ACTIONS_ENABLED=true on the server.",
  apIp: "IP",
  sshUser: "SSH user",
  sshPassword: "SSH password",
  showPassword: "Show password",
  hidePassword: "Hide password",
  copyPassword: "Copy password",
  sshSiteWideHelp:
    "SSH credentials are shared for all access points on the same WLC site (Device Authentication).",
  sshPasswordChanged:
    "SSH password has changed on the WLC since the last check. Refresh or verify in UniFi Device Authentication.",
  sshPasswordUnavailable:
    "The WLC API did not return a device SSH password. Check Device Authentication in the UniFi UI.",
  sshCredentialsDisabled:
    "SSH credential viewing is disabled. Set CREDENTIALS_VIEW_ENABLED=true on the server.",
  firmwareUpgradeWarning:
    "This will reboot the access point during the upgrade. Schedule during a maintenance window."
};

type AppText = typeof text;

export function App({ client = new ApiClient() }: AppProps) {
  const [controllers, setControllers] = useState<Controller[]>([]);
  const [selectedId, setSelectedId] = useState("default");
  const [inventory, setInventory] = useState<InventoryResponse<AccessPoint> | null>(null);
  const [firmwareInventory, setFirmwareInventory] = useState<ApFirmwareInventoryItem[]>([]);
  const [sshAccess, setSshAccess] = useState<ApSshInventoryResponse | null>(null);
  const [sshStatus, setSshStatus] = useState<ApSshAccessStatus | null>(null);
  const [autoUpgrade, setAutoUpgrade] = useState<AutoUpgradeStatus | null>(null);
  const [analysis, setAnalysis] = useState<AnalysisResult | null>(null);
  const [form, setForm] = useState<ControllerCreateRequest>(defaultForm);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [proposals, setProposals] = useState<Record<string, ActionProposal>>({});
  const [aiExplanations, setAiExplanations] = useState<Record<string, AIExplanation>>({});
  const [aiLoading, setAiLoading] = useState<Record<string, boolean>>({});
  const [error, setError] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [monitoring, setMonitoring] = useState<ControllerMonitoringResponse | null>(null);
  const [aiWatch, setAiWatch] = useState<ControllerAIWatchResponse | null>(null);

  const selectedController = useMemo(
    () => controllers.find((controller) => controller.id === selectedId),
    [controllers, selectedId]
  );

  const recommendations = analysis?.recommendations ?? [];
  const criticalCount = recommendations.filter((rec) => rec.severity === "critical").length;
  const highCount = recommendations.filter((rec) => rec.severity === "high").length;
  const avgChannelUtil = monitoring?.latest?.avg_channel_util_pct ?? null;
  const maxChannelUtil = monitoring?.latest?.max_channel_util_pct ?? null;
  const aiQualityScore = aiWatch?.latest?.quality_score ?? null;
  const actionsEnabled = autoUpgrade?.actions_enabled ?? false;

  async function refreshSshAccess(controllerId = selectedId) {
    try {
      const status = await client.getApSshAccessStatus(controllerId);
      setSshStatus(status);
      if (status.credentials_view_enabled) {
        const access = await client.getApSshAccess(controllerId);
        setSshAccess(access);
      } else {
        setSshAccess(null);
      }
    } catch {
      setSshStatus(null);
      setSshAccess(null);
    }
  }

  async function refreshFirmwareInventory(controllerId = selectedId) {
    try {
      const [inventoryResult, autoUpgradeStatus] = await Promise.all([
        client.getControllerFirmwareInventory(controllerId),
        client.getAutoUpgradeStatus()
      ]);
      setFirmwareInventory(inventoryResult.items);
      setAutoUpgrade(autoUpgradeStatus);
      await refreshSshAccess(controllerId);
    } catch {
      setFirmwareInventory([]);
      setAutoUpgrade(null);
      setSshAccess(null);
      setSshStatus(null);
    }
  }

  async function refreshAIWatch(controllerId = selectedId) {
    try {
      const response = await client.getControllerAIWatch(controllerId);
      setAiWatch(response);
    } catch {
      setAiWatch(null);
    }
  }

  async function refreshMonitoring(controllerId = selectedId) {
    try {
      const response = await client.getControllerMonitoring(controllerId);
      setMonitoring(response);
    } catch {
      setMonitoring(null);
    }
  }

  async function refreshControllers() {
    const result = await client.listControllers();
    setControllers(result);
    if (!result.some((controller) => controller.id === selectedId)) {
      setSelectedId(result[0]?.id ?? "default");
    }
  }

  async function loadSelectedController(controllerId = selectedId) {
    setIsLoading(true);
    setError(null);
    setMessage(null);
    try {
      const [aps, recommendationsResult, monitoringResult, aiWatchResult, firmwareResult, autoUpgradeStatus, sshStatusResult] =
        await Promise.all([
        client.getControllerAccessPoints(controllerId),
        client.analyzeController(controllerId),
        client.getControllerMonitoring(controllerId),
        client.getControllerAIWatch(controllerId),
        client.getControllerFirmwareInventory(controllerId),
        client.getAutoUpgradeStatus(),
        client.getApSshAccessStatus(controllerId)
      ]);
      setInventory(aps);
      setAnalysis(recommendationsResult);
      setMonitoring(monitoringResult);
      setAiWatch(aiWatchResult);
      setFirmwareInventory(firmwareResult.items);
      setAutoUpgrade(autoUpgradeStatus);
      setSshStatus(sshStatusResult);
      if (sshStatusResult.credentials_view_enabled) {
        const access = await client.getApSshAccess(controllerId);
        setSshAccess(access);
      } else {
        setSshAccess(null);
      }
    } catch (err) {
      setError(formatError(err, text.unknownError));
      setInventory(null);
      setAnalysis(null);
      setMonitoring(null);
      setAiWatch(null);
      setFirmwareInventory([]);
      setAutoUpgrade(null);
      setSshAccess(null);
      setSshStatus(null);
    } finally {
      setIsLoading(false);
    }
  }

  async function submitController(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setMessage(null);
    try {
      if (editingId) {
        const updated = await client.updateController(editingId, {
          name: form.name,
          base_url: form.base_url,
          ...(form.username ? { username: form.username } : {}),
          ...(form.password ? { password: form.password } : {}),
          site: form.site,
          verify_ssl: form.verify_ssl,
          mock_mode: form.mock_mode,
          enabled: form.enabled
        });
        setEditingId(null);
        setForm(defaultForm);
        await refreshControllers();
        setSelectedId(updated.id);
        await loadSelectedController(updated.id);
        setMessage(text.controllerUpdated(updated.name));
        return;
      }

      const created = await client.addController(form);
      setForm(defaultForm);
      await refreshControllers();
      setSelectedId(created.id);
      await loadSelectedController(created.id);
      setMessage(text.controllerAdded(created.name));
    } catch (err) {
      setError(formatError(err, text.unknownError));
    }
  }

  function startEditController(controller: Controller) {
    if (controller.id === "default") {
      setMessage(text.cannotEditDefault);
      return;
    }
    setError(null);
    setMessage(null);
    setEditingId(controller.id);
    setForm({
      name: controller.name,
      base_url: controller.base_url,
      username: "",
      password: "",
      site: controller.site,
      verify_ssl: controller.verify_ssl,
      mock_mode: controller.mock_mode,
      enabled: controller.enabled
    });
  }

  function cancelEditController() {
    setEditingId(null);
    setForm(defaultForm);
  }

  async function deleteController(controller: Controller) {
    if (controller.id === "default") {
      setMessage(text.cannotEditDefault);
      return;
    }
    if (!globalThis.confirm(text.deleteConfirm(controller.name))) {
      return;
    }
    setError(null);
    setMessage(null);
    try {
      await client.deleteController(controller.id);
      await refreshControllers();
      if (selectedId === controller.id) {
        setSelectedId("default");
        await loadSelectedController("default");
      }
      if (editingId === controller.id) {
        cancelEditController();
      }
      setMessage(text.controllerDeleted(controller.name));
    } catch (err) {
      setError(formatError(err, text.unknownError));
    }
  }

  async function proposeRecommendation(recommendation: Recommendation) {
    setError(null);
    setMessage(null);
    try {
      const proposal = await client.proposeAction(
        recommendation.id,
        selectedId,
        recommendation.rule_id,
        recommendation.evidence
      );
      setProposals((current) => ({ ...current, [recommendation.id]: proposal }));
      setMessage(text.proposalCreated);
    } catch (err) {
      setError(formatError(err, text.unknownError));
    }
  }

  async function approveRecommendation(recommendation: Recommendation) {
    const proposal = proposals[recommendation.id];
    if (!proposal) return;
    try {
      const approved = await client.approveAction(proposal.id);
      setProposals((current) => ({ ...current, [recommendation.id]: approved }));
      setMessage(text.proposalApproved);
    } catch (err) {
      setError(formatError(err, text.unknownError));
    }
  }

  async function executeRecommendation(recommendation: Recommendation) {
    const proposal = proposals[recommendation.id];
    if (!proposal) return;
    try {
      const result = await client.executeAction(proposal.id);
      setProposals((current) => ({
        ...current,
        [recommendation.id]: { ...proposal, status: "executed", backup_id: result.backup_id }
      }));
      setMessage(text.actionExecuted);
      await loadSelectedController();
    } catch (err) {
      setError(formatError(err, text.unknownError));
    }
  }

  async function rollbackRecommendation(recommendation: Recommendation) {
    const proposal = proposals[recommendation.id];
    if (!proposal) return;
    try {
      await client.rollbackAction(proposal.id);
      setProposals((current) => ({
        ...current,
        [recommendation.id]: { ...proposal, status: "rolled_back" }
      }));
      setMessage(text.rollbackDone);
      await loadSelectedController();
    } catch (err) {
      setError(formatError(err, text.unknownError));
    }
  }

  async function explainRecommendation(recommendation: Recommendation) {
    setError(null);
    setAiLoading((current) => ({ ...current, [recommendation.id]: true }));
    try {
      const explanation = await client.explainRecommendation(recommendation.id);
      setAiExplanations((current) => ({ ...current, [recommendation.id]: explanation }));
    } catch (err) {
      setError(formatError(err, text.unknownError));
    } finally {
      setAiLoading((current) => ({ ...current, [recommendation.id]: false }));
    }
  }

  useEffect(() => {
    void refreshControllers().catch((err) => setError(formatError(err, text.unknownError)));
  }, []);

  useEffect(() => {
    if (controllers.length > 0) {
      void loadSelectedController(selectedId);
    }
  }, [selectedId, controllers.length]);

  useEffect(() => {
    if (!monitoring?.status.enabled) {
      return;
    }

    const intervalMs = Math.max(monitoring.status.interval_seconds, 10) * 1000;
    const timer = setInterval(() => {
      void refreshMonitoring(selectedId);
    }, intervalMs);

    return () => clearInterval(timer);
  }, [selectedId, monitoring?.status.enabled, monitoring?.status.interval_seconds]);

  useEffect(() => {
    if (!aiWatch?.status.active) {
      return;
    }

    const intervalMs = Math.max(aiWatch.status.interval_seconds, 60) * 1000;
    const timer = setInterval(() => {
      void refreshAIWatch(selectedId);
    }, intervalMs);

    return () => clearInterval(timer);
  }, [selectedId, aiWatch?.status.active, aiWatch?.status.interval_seconds]);

  return (
    <main className="app-shell">
      <header className="hero">
        <div className="hero-brand">
          <div aria-hidden="true" className="brand-icon">
            U
          </div>
          <div>
            <p className="eyebrow">{text.eyebrow}</p>
            <h1>UniFi AI Optimizer</h1>
            <p className="hero-copy">{text.heroCopy}</p>
          </div>
        </div>
        <div className="hero-actions">
          <a className="secondary-link" href="/docs">
            API / Swagger
          </a>
          <button type="button" onClick={() => void loadSelectedController()}>
            {text.refreshAnalysis}
          </button>
        </div>
      </header>

      {error ? <p role="alert" className="notice error">{error}</p> : null}
      {message ? <p className="notice success">{message}</p> : null}

      <section className="summary-grid" aria-label={text.summaryLabel}>
        <SummaryCard label={text.controllers} value={controllers.length} help={text.allControllers} />
        <SummaryCard label={text.aps} value={inventory?.count ?? "-"} help={inventory ? `${inventory.source} data` : text.selectWlc} />
        <SummaryCard label={text.criticalFindings} value={criticalCount} help={text.checkFirst} tone={criticalCount > 0 ? "critical" : "good"} />
        <SummaryCard label={text.highPriority} value={highCount} help={text.performanceLikely} tone={highCount > 0 ? "warning" : "good"} />
        <SummaryCard
          label={text.monitoringAvgUtil}
          value={formatUtilPercent(avgChannelUtil)}
          help={text.monitoringUtilHelp}
          tone={utilTone(avgChannelUtil)}
        />
        <SummaryCard
          label={text.monitoringMaxUtil}
          value={formatUtilPercent(maxChannelUtil)}
          help={monitoring?.latest ? `${text.monitoringLastUpdated}: ${formatTimestamp(monitoring.latest.collected_at)}` : text.monitoringUtilHelp}
          tone={utilTone(maxChannelUtil)}
        />
        <SummaryCard
          label={text.aiWatchQualityScore}
          value={aiQualityScore ?? "-"}
          help={aiWatch?.latest ? `${text.aiWatchLastEvaluated}: ${formatTimestamp(aiWatch.latest.evaluated_at)}` : text.aiWatchNoData}
          tone={aiQualityTone(aiWatch?.latest?.overall_status)}
        />
      </section>

      {firmwareInventory.length > 0 ? (
        <FirmwareInventoryPanel
          client={client}
          controllerId={selectedId}
          items={firmwareInventory}
          autoUpgrade={autoUpgrade}
          sshAccess={sshAccess}
          sshStatus={sshStatus}
          actionsEnabled={actionsEnabled}
          onInventoryRefresh={() => refreshFirmwareInventory(selectedId)}
          onAutoUpgradeChange={setAutoUpgrade}
          text={{
            apInventoryTitle: text.apInventoryTitle,
            apInventorySubtitle: text.apInventorySubtitle,
            apModel: text.apModel,
            apFirmware: text.apFirmware,
            apPlatform: text.apPlatform,
            apState: text.apState,
            apIp: text.apIp,
            sshUser: text.sshUser,
            sshPassword: text.sshPassword,
            showPassword: text.showPassword,
            hidePassword: text.hidePassword,
            copyPassword: text.copyPassword,
            firmwareStatus: text.firmwareStatus,
            latestFirmware: text.latestFirmware,
            selectAllUpgradable: text.selectAllUpgradable,
            upgradeSelected: text.upgradeSelected,
            upgradeAp: text.upgradeAp,
            autoUpgradeMode: text.autoUpgradeMode,
            autoUpgradeHelp: text.autoUpgradeHelp,
            autoUpgradeActive: text.autoUpgradeActive,
            autoUpgradeRequiresActions: text.autoUpgradeRequiresActions,
            firmwareUpgradeWarning: text.firmwareUpgradeWarning,
            sshSiteWideHelp: text.sshSiteWideHelp,
            sshPasswordChanged: text.sshPasswordChanged,
            sshPasswordUnavailable: text.sshPasswordUnavailable,
            sshCredentialsDisabled: text.sshCredentialsDisabled
          }}
        />
      ) : null}

      <section className="workbench">
        <section className="card step-card" aria-label={text.chooseWlcTitle}>
          <StepHeader step="1" title={text.chooseWlcTitle} subtitle={text.chooseWlcSubtitle} />
          <div className="controller-list">
            {controllers.map((controller) => (
              <article
                className={`controller-card ${controller.id === selectedId ? "selected" : ""}`}
                key={controller.id}
              >
                <button
                  className="controller-select"
                  onClick={() => setSelectedId(controller.id)}
                  type="button"
                >
                  <span className="controller-name">{controller.name}</span>
                  <span>{controller.base_url}</span>
                  <span className={controller.mock_mode ? "badge neutral" : "badge good"}>
                    {controller.mock_mode ? "Mock" : "Live"}
                  </span>
                </button>
                {controller.id !== "default" ? (
                  <div className="controller-actions">
                    <button type="button" onClick={() => startEditController(controller)}>
                      {text.edit}
                    </button>
                    <button className="danger-button" type="button" onClick={() => void deleteController(controller)}>
                      {text.delete}
                    </button>
                  </div>
                ) : null}
              </article>
            ))}
          </div>
          {selectedController ? (
            <p className="helper">
              {text.selectedWlc}: <strong>{selectedController.name}</strong>, site <strong>{selectedController.site}</strong>.
            </p>
          ) : (
            <p className="helper">{text.noWlc}</p>
          )}
        </section>

        <section className="card step-card" aria-label={text.addWlcTitle}>
          <StepHeader
            step="2"
            title={editingId ? text.saveWlc : text.addWlcTitle}
            subtitle={editingId ? "Update controller details. Leave password empty to keep the current password." : text.addWlcSubtitle}
          />
          <form aria-label={text.addWlcForm} onSubmit={submitController}>
            <div className="form-grid">
              <label>
                {text.wlcName}
                <input
                  placeholder={text.wlcPlaceholder}
                  value={form.name}
                  onChange={(event) => setForm({ ...form, name: event.target.value })}
                  required
                />
              </label>
              <label>
                Controller URL
                <input
                  placeholder="https://unifi-controller.example.com:8443"
                  value={form.base_url}
                  onChange={(event) => setForm({ ...form, base_url: event.target.value })}
                  required
                />
              </label>
              <label>
                Site
                <input
                  value={form.site}
                  onChange={(event) => setForm({ ...form, site: event.target.value })}
                  required
                />
              </label>
              <label>
                {text.username}
                <input
                  autoComplete="username"
                  value={form.username}
                  onChange={(event) => setForm({ ...form, username: event.target.value })}
                  placeholder={editingId ? "Leave empty to keep current username" : undefined}
                  required={!editingId}
                />
              </label>
              <label>
                {text.password}
                <input
                  autoComplete="current-password"
                  value={form.password}
                  onChange={(event) => setForm({ ...form, password: event.target.value })}
                  required={!editingId}
                  type="password"
                />
              </label>
            </div>
            <div className="checkbox-row">
              <label className="checkbox">
                <input
                  checked={form.verify_ssl}
                  onChange={(event) => setForm({ ...form, verify_ssl: event.target.checked })}
                  type="checkbox"
                />
                {text.verifySsl}
              </label>
              <label className="checkbox">
                <input
                  checked={form.mock_mode}
                  onChange={(event) => setForm({ ...form, mock_mode: event.target.checked })}
                  type="checkbox"
                />
                {text.addAsMock}
              </label>
            </div>
            <div className="form-actions">
              <button type="submit">{editingId ? text.saveWlc : text.addWlc}</button>
              {editingId ? (
                <button className="secondary-button" type="button" onClick={cancelEditController}>
                  {text.cancelEdit}
                </button>
              ) : null}
            </div>
          </form>
        </section>
      </section>

      {selectedId ? (
        <MonitoringPanel
          monitoring={monitoring}
          text={{
            title: text.monitoringTitle,
            subtitle: text.monitoringSubtitle,
            lastUpdated: text.monitoringLastUpdated,
            refreshEvery: text.monitoringRefreshEvery,
            waiting: text.monitoringWaiting,
            disabled: text.monitoringDisabled,
            totalClients: text.monitoringTotalClients,
            connectedAps: text.monitoringConnectedAps,
            offlineAps: text.monitoringOfflineAps,
            avgUtil: text.monitoringAvgUtil,
            maxUtil: text.monitoringMaxUtil,
            apName: text.monitoringApName,
            apStatus: text.monitoringApStatus,
            clients: text.monitoringClients,
            utilization: text.monitoringUtilization,
            noData: text.monitoringNoData,
            pollError: text.monitoringPollError,
            statusConnected: text.monitoringStatusConnected,
            statusOffline: text.monitoringStatusOffline,
            statusUnknown: text.monitoringStatusUnknown
          }}
        />
      ) : null}

      {selectedId ? (
        <AIWatchPanel
          aiWatch={aiWatch}
          text={{
            title: text.aiWatchTitle,
            subtitle: text.aiWatchSubtitle,
            waiting: text.aiWatchWaiting,
            disabledAi: text.aiWatchDisabledAi,
            disabledWatch: text.aiWatchDisabledWatch,
            inactive: text.aiWatchInactive,
            lastEvaluated: text.aiWatchLastEvaluated,
            refreshEvery: text.aiWatchRefreshEvery,
            qualityScore: text.aiWatchQualityScore,
            overallStatus: text.aiWatchOverallStatus,
            summary: text.aiWatchSummary,
            concerns: text.aiWatchConcerns,
            suggestions: text.aiWatchSuggestions,
            noData: text.aiWatchNoData,
            skipped: text.aiWatchSkipped,
            error: text.aiWatchError,
            statusGood: text.aiWatchStatusGood,
            statusDegraded: text.aiWatchStatusDegraded,
            statusCritical: text.aiWatchStatusCritical,
            statusUnknown: text.aiWatchStatusUnknown,
            configTrend: text.aiWatchConfigTrend,
            configRules: text.aiWatchConfigRules,
            configTrigger: text.aiWatchConfigTrigger
          }}
        />
      ) : null}

      <section className="card recommendations-panel" aria-label={text.recommendationsLabel}>
        <div className="section-heading">
          <StepHeader step="3" title={text.recommendationsTitle} subtitle={text.recommendationsSubtitle} />
          <button
            type="button"
            disabled={isLoading || controllers.length === 0}
            onClick={() => void loadSelectedController()}
          >
            {isLoading ? text.analyzing : text.runAnalysis}
          </button>
        </div>

        {isLoading ? <p className="helper">{text.loading}</p> : null}

        {recommendations.length === 0 && !isLoading ? (
          <div className="empty-state">
            <h3>{text.emptyTitle}</h3>
            <p>{text.emptyText}</p>
          </div>
        ) : (
          <ul className="recommendations">
            {recommendations.map((recommendation) => (
              <RecommendationCard
                key={recommendation.id}
                recommendation={recommendation}
                proposal={proposals[recommendation.id]}
                aiExplanation={aiExplanations[recommendation.id]}
                isAiLoading={Boolean(aiLoading[recommendation.id])}
                severityLabels={severityLabels}
                text={text}
                onApprove={() => void approveRecommendation(recommendation)}
                onExecute={() => void executeRecommendation(recommendation)}
                onExplain={() => void explainRecommendation(recommendation)}
                onPropose={() => void proposeRecommendation(recommendation)}
                onRollback={() => void rollbackRecommendation(recommendation)}
                canPropose={canProposeAction(recommendation)}
              />
            ))}
          </ul>
        )}
      </section>
    </main>
  );
}

function SummaryCard({ label, value, help, tone = "neutral" }: { label: string; value: number | string; help: string; tone?: "neutral" | "good" | "warning" | "critical" }) {
  return (
    <article className={`summary-card ${tone}`}>
      <span>{label}</span>
      <strong>{value}</strong>
      <small>{help}</small>
    </article>
  );
}

function StepHeader({ step, title, subtitle }: { step: string; title: string; subtitle: string }) {
  return (
    <div className="step-header">
      <span className="step-number">{step}</span>
      <div>
        <h2>{title}</h2>
        <p>{subtitle}</p>
      </div>
    </div>
  );
}

function RecommendationCard({
  recommendation,
  proposal,
  aiExplanation,
  isAiLoading,
  severityLabels,
  text,
  onApprove,
  onExecute,
  onExplain,
  onPropose,
  onRollback,
  canPropose
}: {
  recommendation: Recommendation;
  proposal?: ActionProposal;
  aiExplanation?: AIExplanation;
  isAiLoading: boolean;
  severityLabels: Record<Recommendation["severity"], string>;
  text: AppText;
  onApprove: () => void;
  onExecute: () => void;
  onExplain: () => void;
  onPropose: () => void;
  onRollback: () => void;
  canPropose: boolean;
}) {
  const installedFirmware = recommendation.evidence.installed_firmware ?? recommendation.evidence.firmware;
  const latestFirmware = recommendation.evidence.latest_firmware;
  const model = recommendation.evidence.model;
  return (
    <li className={`recommendation ${recommendation.severity}`}>
      <div className="recommendation-top">
        <span className={`severity ${recommendation.severity}`}>{severityLabels[recommendation.severity]}</span>
        <span className="confidence">{Math.round(recommendation.confidence_score * 100)}% {text.confidence}</span>
      </div>
      <h3>{recommendation.finding}</h3>
      <p className="affected">{text.affects}: {recommendation.affected_device}</p>
      {recommendation.rule_id === "stale_firmware" && (model || installedFirmware || latestFirmware) ? (
        <p className="firmware-evidence">
          {model ? `${text.apModel}: ${String(model)}. ` : ""}
          {installedFirmware ? `${text.apFirmware}: ${String(installedFirmware)}. ` : ""}
          {latestFirmware ? `Latest: ${String(latestFirmware)}.` : ""}
        </p>
      ) : null}
      {recommendation.rule_id === "stale_firmware" ? (
        <p className="notice warning">{text.firmwareUpgradeWarning}</p>
      ) : null}
      <div className="recommendation-grid">
        <div>
          <h4>{text.why}</h4>
          <p>{recommendation.reasoning}</p>
        </div>
        <div>
          <h4>{text.proposedAction}</h4>
          <p>{recommendation.recommended_action}</p>
        </div>
        <div>
          <h4>{text.riskRollback}</h4>
          <p>
            {text.risk}: {recommendation.risk_level}. {recommendation.rollback_hint}
          </p>
        </div>
      </div>
      <p className="approval">
        {recommendation.approval_required ? text.approvalRequired : text.approvalNotRequired}
      </p>
      <div className="action-flow">
        <button type="button" onClick={onExplain} disabled={isAiLoading}>
          {isAiLoading ? text.aiExplaining : text.aiExplain}
        </button>
        {!proposal && canPropose ? (
          <button type="button" onClick={onPropose}>
            {text.proposeAction}
          </button>
        ) : null}
        {proposal?.status === "pending_approval" ? (
          <button type="button" onClick={onApprove}>
            {text.approve}
          </button>
        ) : null}
        {proposal?.status === "approved" ? (
          <button type="button" onClick={onExecute}>
            {text.execute}
          </button>
        ) : null}
        {proposal?.status === "executed" ? (
          <button className="danger-button" type="button" onClick={onRollback}>
            Rollback
          </button>
        ) : null}
        {proposal ? <span className="flow-status">{text.status}: {proposal.status}</span> : null}
      </div>
      {aiExplanation ? (
        <div className="ai-explanation">
          <h4>{text.aiHeading}</h4>
          <p>{aiExplanation.explanation}</p>
          <small>{aiExplanation.provider} / {aiExplanation.model}</small>
        </div>
      ) : null}
    </li>
  );
}

function formatError(err: unknown, fallback = "Unknown error"): string {
  if (err instanceof ApiError && err.body && typeof err.body === "object" && "detail" in err.body) {
    return String(err.body.detail);
  }
  return err instanceof Error ? err.message : fallback;
}

function formatUtilPercent(value: number | null | undefined): string {
  if (value === null || value === undefined) {
    return "-";
  }
  return `${Math.round(value)}%`;
}

function formatTimestamp(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return value;
  }
  return date.toLocaleString();
}

function utilTone(value: number | null | undefined): "neutral" | "good" | "warning" | "critical" {
  if (value === null || value === undefined) {
    return "neutral";
  }
  if (value >= 80) {
    return "critical";
  }
  if (value >= 60) {
    return "warning";
  }
  return "good";
}

function aiQualityTone(status: string | undefined): "neutral" | "good" | "warning" | "critical" {
  if (status === "good") {
    return "good";
  }
  if (status === "degraded") {
    return "warning";
  }
  if (status === "critical") {
    return "critical";
  }
  return "neutral";
}
