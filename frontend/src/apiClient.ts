import type {
  AnalysisResult,
  ActionProposal,
  ActionResponse,
  AIExplanation,
  AIWatchLiveResponse,
  AIWatchStatus,
  Controller,
  ControllerAIWatchResponse,
  ControllerCreateRequest,
  ControllerMonitoringResponse,
  ControllerUpdateRequest,
  HealthStatus,
  InventoryResponse,
  MonitoringLiveResponse,
  MonitoringStatus,
  MultiControllerAnalysis,
  AccessPoint,
  ApFirmwareInventoryItem,
  ApSshAccessStatus,
  ApSshInventoryResponse,
  AutoUpgradeStatus,
  BulkFirmwareUpgradeResponse,
  FirmwareInventoryResponse
} from "./types";
import { actionTypeForRule } from "./actionTypes";

export class ApiError extends Error {
  constructor(
    message: string,
    public readonly status: number,
    public readonly body?: unknown
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export interface ApiClientOptions {
  baseUrl?: string;
  fetcher?: typeof fetch;
}

export class ApiClient {
  private readonly baseUrl: string;
  private readonly fetcher: typeof fetch;

  constructor(options: ApiClientOptions = {}) {
    this.baseUrl = (options.baseUrl ?? "").replace(/\/$/, "");
    this.fetcher = options.fetcher ?? ((...args) => globalThis.fetch(...args));
  }

  async getHealth(): Promise<HealthStatus> {
    return this.getJson<HealthStatus>("/health");
  }

  async analyze(): Promise<AnalysisResult> {
    return this.getJson<AnalysisResult>("/optimizer/analyze");
  }

  async listControllers(): Promise<Controller[]> {
    return this.getJson<Controller[]>("/controllers");
  }

  async addController(payload: ControllerCreateRequest): Promise<Controller> {
    return this.postJson<Controller>("/controllers", payload);
  }

  async updateController(controllerId: string, payload: ControllerUpdateRequest): Promise<Controller> {
    return this.putJson<Controller>(`/controllers/${controllerId}`, payload);
  }

  async deleteController(controllerId: string): Promise<void> {
    await this.deleteJson(`/controllers/${controllerId}`);
  }

  async getControllerAccessPoints(controllerId: string): Promise<InventoryResponse<AccessPoint>> {
    return this.getJson<InventoryResponse<AccessPoint>>(`/controllers/${controllerId}/inventory/aps`);
  }

  async analyzeController(controllerId: string): Promise<AnalysisResult> {
    return this.getJson<AnalysisResult>(`/controllers/${controllerId}/optimizer/analyze`);
  }

  async analyzeAll(): Promise<MultiControllerAnalysis> {
    return this.getJson<MultiControllerAnalysis>("/optimizer/analyze-all");
  }

  async getControllerFirmwareInventory(controllerId: string): Promise<FirmwareInventoryResponse> {
    return this.getJson<FirmwareInventoryResponse>(`/controllers/${controllerId}/firmware/inventory`);
  }

  async upgradeSelectedFirmware(controllerId: string, macs: string[]): Promise<BulkFirmwareUpgradeResponse> {
    return this.postJson<BulkFirmwareUpgradeResponse>("/firmware/upgrade-selected", {
      controller_id: controllerId,
      macs,
      approved_by: "web-ui"
    });
  }

  async getAutoUpgradeStatus(): Promise<AutoUpgradeStatus> {
    return this.getJson<AutoUpgradeStatus>("/firmware/auto-upgrade/status");
  }

  async setAutoUpgradeMode(enabled: boolean): Promise<AutoUpgradeStatus> {
    return this.postJson<AutoUpgradeStatus>("/firmware/auto-upgrade/mode", { enabled });
  }

  async getApSshAccessStatus(controllerId: string): Promise<ApSshAccessStatus> {
    return this.getJson<ApSshAccessStatus>(
      `/controllers/${controllerId}/inventory/aps/ssh-access/status`
    );
  }

  async getApSshAccess(controllerId: string): Promise<ApSshInventoryResponse> {
    return this.getJson<ApSshInventoryResponse>(
      `/controllers/${controllerId}/inventory/aps/ssh-access`
    );
  }

  async proposeAction(
    recommendationId: string,
    controllerId: string,
    ruleId: string,
    params: Record<string, unknown> = {}
  ): Promise<ActionProposal> {
    const actionType = actionTypeForRule(ruleId);
    if (!actionType) {
      throw new Error(`No automated action is available for rule '${ruleId}'`);
    }
    return this.postJson<ActionProposal>("/actions/propose", {
      recommendation_id: recommendationId,
      controller_id: controllerId,
      action_type: actionType,
      params
    });
  }

  async approveAction(proposalId: string, approvedBy = "web-ui"): Promise<ActionProposal> {
    return this.postJson<ActionProposal>("/actions/approve", {
      proposal_id: proposalId,
      approved_by: approvedBy
    });
  }

  async executeAction(proposalId: string, approvedBy = "web-ui"): Promise<ActionResponse> {
    return this.postJson<ActionResponse>("/actions/execute", {
      proposal_id: proposalId,
      approved_by: approvedBy
    });
  }

  async rollbackAction(proposalId: string, approvedBy = "web-ui"): Promise<ActionResponse> {
    return this.postJson<ActionResponse>("/actions/rollback", {
      proposal_id: proposalId,
      approved_by: approvedBy
    });
  }

  async explainRecommendation(recommendationId: string): Promise<AIExplanation> {
    return this.postJson<AIExplanation>("/ai/explain", {
      recommendation_id: recommendationId
    });
  }

  async getMonitoringStatus(): Promise<MonitoringStatus> {
    return this.getJson<MonitoringStatus>("/monitoring/status");
  }

  async getMonitoringLive(): Promise<MonitoringLiveResponse> {
    return this.getJson<MonitoringLiveResponse>("/monitoring/live");
  }

  async getControllerMonitoring(controllerId: string, limit = 60): Promise<ControllerMonitoringResponse> {
    return this.getJson<ControllerMonitoringResponse>(
      `/monitoring/controllers/${controllerId}?limit=${limit}`
    );
  }

  async pollMonitoring(): Promise<MonitoringLiveResponse> {
    return this.postJson<MonitoringLiveResponse>("/monitoring/poll", {});
  }

  async getAIWatchStatus(): Promise<AIWatchStatus> {
    return this.getJson<AIWatchStatus>("/ai/watch/status");
  }

  async getControllerAIWatch(controllerId: string, limit = 12): Promise<ControllerAIWatchResponse> {
    return this.getJson<ControllerAIWatchResponse>(`/ai/watch/controllers/${controllerId}?limit=${limit}`);
  }

  async evaluateAIWatch(controllerId?: string): Promise<ControllerAIWatchResponse | AIWatchLiveResponse> {
    if (controllerId) {
      return this.postJson<ControllerAIWatchResponse>(`/ai/watch/controllers/${controllerId}/evaluate`, {});
    }
    return this.postJson<AIWatchLiveResponse>("/ai/watch/evaluate", {});
  }

  private async getJson<T>(path: string): Promise<T> {
    const response = await this.fetcher(`${this.baseUrl}${path}`, {
      headers: { Accept: "application/json" }
    });

    if (!response.ok) {
      const body = await readBodySafely(response);
      throw new ApiError(`Request failed with HTTP ${response.status}`, response.status, body);
    }

    return response.json() as Promise<T>;
  }

  private async postJson<T>(path: string, payload: unknown): Promise<T> {
    const response = await this.fetcher(`${this.baseUrl}${path}`, {
      method: "POST",
      headers: { Accept: "application/json", "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    });

    if (!response.ok) {
      const body = await readBodySafely(response);
      throw new ApiError(`Request failed with HTTP ${response.status}`, response.status, body);
    }

    return response.json() as Promise<T>;
  }

  private async putJson<T>(path: string, payload: unknown): Promise<T> {
    const response = await this.fetcher(`${this.baseUrl}${path}`, {
      method: "PUT",
      headers: { Accept: "application/json", "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    });

    if (!response.ok) {
      const body = await readBodySafely(response);
      throw new ApiError(`Request failed with HTTP ${response.status}`, response.status, body);
    }

    return response.json() as Promise<T>;
  }

  private async deleteJson(path: string): Promise<void> {
    const response = await this.fetcher(`${this.baseUrl}${path}`, {
      method: "DELETE",
      headers: { Accept: "application/json" }
    });

    if (!response.ok) {
      const body = await readBodySafely(response);
      throw new ApiError(`Request failed with HTTP ${response.status}`, response.status, body);
    }
  }
}

async function readBodySafely(response: Response): Promise<unknown> {
  try {
    return await response.json();
  } catch {
    return await response.text().catch(() => undefined);
  }
}

export const apiClient = new ApiClient();
