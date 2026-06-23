export interface HealthStatus {
  status: "ok" | "degraded" | "error";
  mock_mode: boolean;
  unifi_reachable: boolean;
}

export interface Recommendation {
  id: string;
  rule_id: string;
  severity: "low" | "medium" | "high" | "critical";
  affected_device: string;
  finding: string;
  reasoning: string;
  recommended_action: string;
  risk_level: "low" | "medium" | "high";
  confidence_score: number;
  approval_required: boolean;
  rollback_hint: string;
  evidence: Record<string, unknown>;
  created_at: string;
}

export interface AnalysisResult {
  analyzed_at: string;
  source: "mock" | "live";
  recommendations: Recommendation[];
  rules_evaluated: string[];
}

export interface Controller {
  id: string;
  name: string;
  base_url: string;
  site: string;
  verify_ssl: boolean;
  mock_mode: boolean;
  enabled: boolean;
  created_at: string;
  updated_at: string;
}

export interface ControllerCreateRequest {
  name: string;
  base_url: string;
  username: string;
  password: string;
  site: string;
  verify_ssl: boolean;
  mock_mode: boolean;
  enabled: boolean;
}

export interface ControllerUpdateRequest {
  name: string;
  base_url: string;
  username?: string;
  password?: string;
  site: string;
  verify_ssl: boolean;
  mock_mode: boolean;
  enabled: boolean;
}

export interface InventoryResponse<T = unknown> {
  source: "mock" | "live";
  count: number;
  items: T[];
}

export interface AccessPoint {
  mac: string;
  name: string;
  model: string;
  state: "connected" | "disconnected" | "offline" | "unknown";
  firmware: string;
  platform_code?: string | null;
  client_count: number;
}

export type FirmwareUpgradeState =
  | "up_to_date"
  | "upgrade_available"
  | "offline"
  | "unknown_model"
  | "unsupported";

export interface ApFirmwareInventoryItem {
  mac: string;
  name: string;
  model: string;
  state: AccessPoint["state"];
  platform_code?: string | null;
  installed_firmware: string;
  ip?: string | null;
  latest_firmware?: string | null;
  download_url?: string | null;
  is_stale: boolean;
  lookup_error?: string | null;
  upgrade_state: FirmwareUpgradeState;
  can_upgrade: boolean;
}

export interface FirmwareInventoryResponse {
  controller_id: string;
  source: "mock" | "live";
  items: ApFirmwareInventoryItem[];
  upgrade_available_count: number;
}

export interface BulkFirmwareUpgradeResponse {
  controller_id: string;
  requested: number;
  succeeded: number;
  failed: number;
  results: Array<{
    mac: string;
    name: string;
    status: string;
    message: string;
    proposal_id?: string | null;
  }>;
}

export interface AutoUpgradeStatus {
  enabled: boolean;
  active: boolean;
  interval_seconds: number;
  actions_enabled: boolean;
  last_run_at?: string | null;
  next_run_at?: string | null;
  last_result?: BulkFirmwareUpgradeResponse | null;
  last_error?: string | null;
}

export interface SiteSshCredentials {
  ssh_enabled: boolean;
  password_auth_enabled: boolean;
  username?: string | null;
  password?: string | null;
  password_available: boolean;
  password_hash?: string | null;
  fetched_at: string;
  lookup_error?: string | null;
}

export interface ApSshAccessItem {
  mac: string;
  name: string;
  model: string;
  state: AccessPoint["state"];
  ip?: string | null;
  ssh_username?: string | null;
  ssh_password?: string | null;
  password_available: boolean;
  ssh_enabled: boolean;
}

export interface ApSshInventoryResponse {
  controller_id: string;
  site: string;
  source: "mock" | "live";
  credentials_view_enabled: boolean;
  site_credentials: SiteSshCredentials;
  items: ApSshAccessItem[];
  password_changed_since_last: boolean;
}

export interface ApSshAccessStatus {
  controller_id: string;
  site: string;
  credentials_view_enabled: boolean;
  ssh_enabled: boolean;
  password_available: boolean;
  password_changed_since_last: boolean;
  username?: string | null;
  last_fetch_at?: string | null;
  password_hash_present: boolean;
  lookup_error?: string | null;
}

export interface MultiControllerAnalysis {
  analyzed_at: string;
  controllers: Record<string, AnalysisResult>;
  errors: Record<string, string>;
}

export interface ActionProposal {
  id: string;
  recommendation_id: string;
  status: "pending_approval" | "approved" | "backed_up" | "executed" | "rolled_back" | "failed";
  controller_id: string;
  action_type: string;
  proposed_action: string;
  affected_device: string;
  backup_id?: string | null;
  approval_required: boolean;
}

export interface ActionResponse {
  status: string;
  message: string;
  proposal_id?: string | null;
  backup_id?: string | null;
}

export interface AIExplanation {
  recommendation_id: string;
  provider: string;
  model: string;
  explanation: string;
}

export interface MonitoringStatus {
  enabled: boolean;
  interval_seconds: number;
  max_samples: number;
  last_poll_at: string | null;
  next_poll_at: string | null;
  controllers_tracked: number;
}

export interface RadioUtilization {
  band: string;
  channel: number | null;
  utilization_pct: number | null;
}

export interface ApMonitorMetrics {
  mac: string;
  name: string;
  state: "connected" | "disconnected" | "offline" | "unknown";
  client_count: number;
  radios: RadioUtilization[];
}

export interface ControllerMonitorSnapshot {
  controller_id: string;
  controller_name: string;
  collected_at: string;
  total_clients: number;
  connected_aps: number;
  offline_aps: number;
  total_aps: number;
  avg_channel_util_pct: number | null;
  max_channel_util_pct: number | null;
  access_points: ApMonitorMetrics[];
  error?: string | null;
}

export interface MonitoringLiveResponse {
  status: MonitoringStatus;
  snapshots: ControllerMonitorSnapshot[];
}

export interface ControllerMonitoringResponse {
  status: MonitoringStatus;
  latest: ControllerMonitorSnapshot | null;
  history: ControllerMonitorSnapshot[];
}

export interface AIWatchConcern {
  severity: "low" | "medium" | "high" | "critical";
  title: string;
  detail: string;
}

export interface AIWatchAssessment {
  id: string;
  controller_id: string;
  controller_name: string;
  evaluated_at: string;
  quality_score: number | null;
  overall_status: "good" | "degraded" | "critical" | "unknown";
  summary: string;
  concerns: AIWatchConcern[];
  suggestions: string[];
  provider: string;
  model: string;
  skipped: boolean;
  skip_reason: string | null;
  metrics_snapshot: Record<string, unknown>;
  error?: string | null;
}

export interface AIWatchStatus {
  enabled: boolean;
  ai_enabled: boolean;
  active: boolean;
  interval_seconds: number;
  max_samples: number;
  include_monitoring_trend: boolean;
  trend_samples: number;
  include_rule_findings: boolean;
  min_util_trigger: number;
  offline_trigger: boolean;
  skip_if_unchanged: boolean;
  temperature: number;
  max_tokens: number;
  last_eval_at: string | null;
  next_eval_at: string | null;
  controllers_tracked: number;
}

export interface ControllerAIWatchResponse {
  status: AIWatchStatus;
  latest: AIWatchAssessment | null;
  history: AIWatchAssessment[];
}

export interface AIWatchLiveResponse {
  status: AIWatchStatus;
  assessments: AIWatchAssessment[];
}
