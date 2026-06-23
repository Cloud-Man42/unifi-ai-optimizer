from datetime import datetime
from enum import Enum
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field


class Severity(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class RiskLevel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class DeviceState(str, Enum):
    CONNECTED = "connected"
    DISCONNECTED = "disconnected"
    OFFLINE = "offline"
    UNKNOWN = "unknown"


class RadioStats(BaseModel):
    band: str
    channel: int | None = None
    channel_width_mhz: int | None = None
    tx_power_dbm: int | None = None
    utilization_pct: float | None = None
    noise_dbm: float | None = None
    tx_retries: int | None = None
    is_dfs: bool = False


class AccessPoint(BaseModel):
    mac: str
    name: str
    model: str
    state: DeviceState
    firmware: str
    platform_code: str | None = None
    ip: str | None = None
    client_count: int = 0
    uptime_seconds: int | None = None
    health_score: float | None = None
    radios: list[RadioStats] = Field(default_factory=list)


class SiteSshCredentials(BaseModel):
    ssh_enabled: bool = False
    password_auth_enabled: bool = False
    username: str | None = None
    password: str | None = None
    password_available: bool = False
    password_hash: str | None = None
    fetched_at: datetime = Field(default_factory=lambda: datetime.now())
    lookup_error: str | None = None


class ApSshAccessItem(BaseModel):
    mac: str
    name: str
    model: str
    state: DeviceState
    ip: str | None = None
    ssh_username: str | None = None
    ssh_password: str | None = None
    password_available: bool = False
    ssh_enabled: bool = False


class ApSshInventoryResponse(BaseModel):
    controller_id: str
    site: str
    source: str
    credentials_view_enabled: bool
    site_credentials: SiteSshCredentials
    items: list[ApSshAccessItem]
    password_changed_since_last: bool = False


class ApSshAccessStatus(BaseModel):
    controller_id: str
    site: str
    credentials_view_enabled: bool
    ssh_enabled: bool = False
    password_available: bool = False
    password_changed_since_last: bool = False
    username: str | None = None
    last_fetch_at: datetime | None = None
    password_hash_present: bool = False
    lookup_error: str | None = None


class FirmwareRelease(BaseModel):
    platform: str
    version: str
    download_url: str
    channel: str = "release"
    fetched_at: datetime = Field(default_factory=lambda: datetime.now())


class ApFirmwareStatus(BaseModel):
    mac: str
    name: str
    model: str
    platform_code: str | None = None
    installed_firmware: str
    ip: str | None = None
    latest_firmware: str | None = None
    download_url: str | None = None
    is_stale: bool = False
    lookup_error: str | None = None


class FirmwareUpgradeState(str, Enum):
    UP_TO_DATE = "up_to_date"
    UPGRADE_AVAILABLE = "upgrade_available"
    OFFLINE = "offline"
    UNKNOWN_MODEL = "unknown_model"
    UNSUPPORTED = "unsupported"


class ApFirmwareInventoryItem(ApFirmwareStatus):
    state: DeviceState
    upgrade_state: FirmwareUpgradeState
    can_upgrade: bool = False


class FirmwareInventoryResponse(BaseModel):
    controller_id: str
    source: str
    items: list[ApFirmwareInventoryItem]
    upgrade_available_count: int = 0


class BulkFirmwareUpgradeRequest(BaseModel):
    controller_id: str = "default"
    macs: list[str] = Field(min_length=1)
    approved_by: str = "web-ui"


class FirmwareUpgradeItemResult(BaseModel):
    mac: str
    name: str
    status: str
    message: str
    proposal_id: str | None = None


class BulkFirmwareUpgradeResponse(BaseModel):
    controller_id: str
    requested: int
    succeeded: int
    failed: int
    results: list[FirmwareUpgradeItemResult]


class AutoUpgradeModeRequest(BaseModel):
    enabled: bool


class AutoUpgradeStatus(BaseModel):
    enabled: bool
    active: bool
    interval_seconds: int
    actions_enabled: bool
    last_run_at: datetime | None = None
    next_run_at: datetime | None = None
    last_result: BulkFirmwareUpgradeResponse | None = None
    last_error: str | None = None


class Client(BaseModel):
    mac: str
    hostname: str | None = None
    ap_mac: str | None = None
    rssi: int | None = None
    snr: int | None = None
    tx_retries: int | None = None
    vlan: int | None = None
    is_wired: bool = False
    connected_seconds: int | None = None


class WlanConfig(BaseModel):
    ssid: str
    enabled: bool = True
    band: str | None = None
    security: str | None = None


class NetworkEvent(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid4()))
    timestamp: datetime
    severity: Severity
    message: str
    device_mac: str | None = None
    event_type: str | None = None


class NetworkAlarm(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid4()))
    timestamp: datetime
    severity: Severity
    message: str
    device_mac: str | None = None


class Recommendation(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid4()))
    rule_id: str
    severity: Severity
    affected_device: str
    finding: str
    reasoning: str
    recommended_action: str
    risk_level: RiskLevel
    confidence_score: float = Field(ge=0.0, le=1.0)
    approval_required: bool = True
    rollback_hint: str
    evidence: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=lambda: datetime.now())


class AnalysisResult(BaseModel):
    analyzed_at: datetime
    source: str
    recommendations: list[Recommendation]
    rules_evaluated: list[str]


class ReportSummary(BaseModel):
    total_aps: int
    total_clients: int
    offline_aps: int
    recommendations_by_severity: dict[str, int]


class OptimizerReport(BaseModel):
    generated_at: datetime
    source: str
    summary: ReportSummary
    top_findings: list[Recommendation]
    recommendations: list[Recommendation]


class InventoryResponse(BaseModel):
    source: str
    count: int
    items: list[Any]


class AppStatus(BaseModel):
    name: str
    version: str
    mode: str
    unifi_connected: bool


class HealthStatus(BaseModel):
    status: str
    mock_mode: bool
    unifi_reachable: bool


class ControllerCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    base_url: str = Field(min_length=1)
    username: str = Field(min_length=1)
    password: str = Field(min_length=1)
    site: str = "default"
    verify_ssl: bool = False
    mock_mode: bool = False
    enabled: bool = True


class ControllerUpdateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    base_url: str = Field(min_length=1)
    username: str | None = Field(default=None, min_length=1)
    password: str | None = Field(default=None, min_length=1)
    site: str = "default"
    verify_ssl: bool = False
    mock_mode: bool = False
    enabled: bool = True


class ControllerPublic(BaseModel):
    id: str
    name: str
    base_url: str
    site: str
    verify_ssl: bool
    mock_mode: bool
    enabled: bool
    created_at: datetime
    updated_at: datetime


class StoredController(ControllerPublic):
    username: str
    password: str

    def to_public(self) -> ControllerPublic:
        return ControllerPublic(
            id=self.id,
            name=self.name,
            base_url=self.base_url,
            site=self.site,
            verify_ssl=self.verify_ssl,
            mock_mode=self.mock_mode,
            enabled=self.enabled,
            created_at=self.created_at,
            updated_at=self.updated_at,
        )


class ControllerHealth(BaseModel):
    controller: ControllerPublic
    health: HealthStatus


class MultiControllerAnalysis(BaseModel):
    analyzed_at: datetime
    controllers: dict[str, AnalysisResult]
    errors: dict[str, str] = Field(default_factory=dict)


class ActionProposalStatus(str, Enum):
    PENDING_APPROVAL = "pending_approval"
    APPROVED = "approved"
    REJECTED = "rejected"
    BACKED_UP = "backed_up"
    EXECUTED = "executed"
    ROLLED_BACK = "rolled_back"
    FAILED = "failed"


class ActionProposal(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid4()))
    recommendation_id: str
    status: ActionProposalStatus = ActionProposalStatus.PENDING_APPROVAL
    controller_id: str = "default"
    action_type: str = "set_2g_channel_width_20"
    proposed_action: str
    affected_device: str
    params: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=lambda: datetime.now())
    approved_at: datetime | None = None
    approved_by: str | None = None
    executed_at: datetime | None = None
    rollback_at: datetime | None = None
    backup_id: str | None = None
    approval_required: bool = True


class ProposeActionRequest(BaseModel):
    recommendation_id: str
    controller_id: str = "default"
    action_type: str = "set_2g_channel_width_20"
    params: dict[str, Any] = Field(default_factory=dict)


class ExecuteActionRequest(BaseModel):
    proposal_id: str
    approved_by: str | None = None


class ApproveActionRequest(BaseModel):
    proposal_id: str
    approved_by: str


class RollbackActionRequest(BaseModel):
    proposal_id: str
    approved_by: str


class ActionExecuteResponse(BaseModel):
    status: str
    message: str
    proposal_id: str | None = None
    backup_id: str | None = None


class AIExplainRequest(BaseModel):
    recommendation_id: str


class AIExplainResponse(BaseModel):
    recommendation_id: str
    provider: str
    model: str
    explanation: str


class RadioUtilization(BaseModel):
    band: str
    channel: int | None = None
    utilization_pct: float | None = None


class ApMonitorMetrics(BaseModel):
    mac: str
    name: str
    state: DeviceState
    client_count: int
    radios: list[RadioUtilization] = Field(default_factory=list)


class ControllerMonitorSnapshot(BaseModel):
    controller_id: str
    controller_name: str
    collected_at: datetime
    total_clients: int
    connected_aps: int
    offline_aps: int
    total_aps: int
    avg_channel_util_pct: float | None = None
    max_channel_util_pct: float | None = None
    access_points: list[ApMonitorMetrics] = Field(default_factory=list)
    error: str | None = None


class MonitoringStatus(BaseModel):
    enabled: bool
    interval_seconds: int
    max_samples: int
    last_poll_at: datetime | None = None
    next_poll_at: datetime | None = None
    controllers_tracked: int = 0


class MonitoringLiveResponse(BaseModel):
    status: MonitoringStatus
    snapshots: list[ControllerMonitorSnapshot]


class ControllerMonitoringResponse(BaseModel):
    status: MonitoringStatus
    latest: ControllerMonitorSnapshot | None = None
    history: list[ControllerMonitorSnapshot] = Field(default_factory=list)


class AIWatchOverallStatus(str, Enum):
    GOOD = "good"
    DEGRADED = "degraded"
    CRITICAL = "critical"
    UNKNOWN = "unknown"


class AIWatchConcern(BaseModel):
    severity: Severity
    title: str
    detail: str


class AIWatchAssessment(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid4()))
    controller_id: str
    controller_name: str
    evaluated_at: datetime = Field(default_factory=lambda: datetime.now())
    quality_score: int | None = Field(default=None, ge=0, le=100)
    overall_status: AIWatchOverallStatus = AIWatchOverallStatus.UNKNOWN
    summary: str
    concerns: list[AIWatchConcern] = Field(default_factory=list)
    suggestions: list[str] = Field(default_factory=list)
    provider: str
    model: str
    skipped: bool = False
    skip_reason: str | None = None
    metrics_snapshot: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None


class AIWatchStatus(BaseModel):
    enabled: bool
    ai_enabled: bool
    active: bool
    interval_seconds: int
    max_samples: int
    include_monitoring_trend: bool
    trend_samples: int
    include_rule_findings: bool
    min_util_trigger: float
    offline_trigger: bool
    skip_if_unchanged: bool
    temperature: float
    max_tokens: int
    last_eval_at: datetime | None = None
    next_eval_at: datetime | None = None
    controllers_tracked: int = 0


class ControllerAIWatchResponse(BaseModel):
    status: AIWatchStatus
    latest: AIWatchAssessment | None = None
    history: list[AIWatchAssessment] = Field(default_factory=list)


class AIWatchLiveResponse(BaseModel):
    status: AIWatchStatus
    assessments: list[AIWatchAssessment]
