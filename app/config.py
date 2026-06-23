from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = Field(default="UniFi AI Optimizer", alias="APP_NAME")
    app_version: str = Field(default="0.1.0", alias="APP_VERSION")
    host: str = Field(default="0.0.0.0", alias="HOST")
    port: int = Field(default=8080, alias="PORT")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")

    unifi_mock_mode: bool = Field(default=True, alias="UNIFI_MOCK_MODE")
    unifi_base_url: str = Field(default="https://192.168.1.1:8443", alias="UNIFI_BASE_URL")
    unifi_username: str = Field(default="", alias="UNIFI_USERNAME")
    unifi_password: str = Field(default="", alias="UNIFI_PASSWORD")
    unifi_site: str = Field(default="default", alias="UNIFI_SITE")
    unifi_verify_ssl: bool = Field(default=False, alias="UNIFI_VERIFY_SSL")
    unifi_timeout_seconds: float = Field(default=15.0, alias="UNIFI_TIMEOUT_SECONDS")
    unifi_mock_fallback: bool = Field(default=False, alias="UNIFI_MOCK_FALLBACK")
    controller_store_path: Path = Field(
        default=Path("storage/controllers.json"), alias="CONTROLLER_STORE_PATH"
    )
    action_audit_path: Path = Field(default=Path("storage/action_audit.json"), alias="ACTION_AUDIT_PATH")
    backup_dir: Path = Field(default=Path("storage/backups"), alias="BACKUP_DIR")

    optimizer_client_overload_threshold: int = Field(
        default=30, alias="OPTIMIZER_CLIENT_OVERLOAD_THRESHOLD"
    )
    optimizer_channel_util_threshold: int = Field(
        default=80, alias="OPTIMIZER_CHANNEL_UTIL_THRESHOLD"
    )
    optimizer_weak_rssi_threshold: int = Field(default=-75, alias="OPTIMIZER_WEAK_RSSI_THRESHOLD")
    optimizer_weak_rssi_min_clients: int = Field(
        default=3, alias="OPTIMIZER_WEAK_RSSI_MIN_CLIENTS"
    )
    optimizer_high_retry_threshold: int = Field(
        default=100, alias="OPTIMIZER_HIGH_RETRY_THRESHOLD"
    )
    optimizer_stale_firmware_baseline: str = Field(
        default="7.0.23", alias="OPTIMIZER_STALE_FIRMWARE_BASELINE"
    )

    firmware_cache_dir: Path = Field(
        default=Path("storage/firmware_cache"), alias="FIRMWARE_CACHE_DIR"
    )
    firmware_channel: str = Field(default="release", alias="FIRMWARE_CHANNEL")
    firmware_catalog_ttl_seconds: int = Field(
        default=3600, alias="FIRMWARE_CATALOG_TTL_SECONDS", ge=60
    )
    firmware_upgrade_timeout_seconds: int = Field(
        default=600, alias="FIRMWARE_UPGRADE_TIMEOUT_SECONDS", ge=30
    )
    firmware_upgrade_poll_seconds: int = Field(
        default=15, alias="FIRMWARE_UPGRADE_POLL_SECONDS", ge=5
    )

    auto_upgrade_enabled: bool = Field(default=False, alias="AUTO_UPGRADE_ENABLED")
    auto_upgrade_interval_seconds: int = Field(
        default=3600, alias="AUTO_UPGRADE_INTERVAL_SECONDS", ge=300
    )
    auto_upgrade_state_path: Path = Field(
        default=Path("storage/auto_upgrade.json"), alias="AUTO_UPGRADE_STATE_PATH"
    )

    actions_enabled: bool = Field(default=False, alias="ACTIONS_ENABLED")
    actions_require_approval: bool = Field(default=True, alias="ACTIONS_REQUIRE_APPROVAL")

    ai_enabled: bool = Field(default=False, alias="AI_ENABLED")
    ai_provider: str = Field(default="ollama", alias="AI_PROVIDER")
    ai_base_url: str = Field(default="http://localhost:11434", alias="AI_BASE_URL")
    ai_model: str = Field(default="qwen2.5:0.5b-instruct", alias="AI_MODEL")
    ai_timeout_seconds: float = Field(default=60.0, alias="AI_TIMEOUT_SECONDS")

    ai_watch_enabled: bool = Field(default=False, alias="AI_WATCH_ENABLED")
    ai_watch_interval_seconds: int = Field(default=300, alias="AI_WATCH_INTERVAL_SECONDS", ge=60)
    ai_watch_history_path: Path = Field(
        default=Path("storage/ai_watch_history.json"), alias="AI_WATCH_HISTORY_PATH"
    )
    ai_watch_max_samples: int = Field(default=48, alias="AI_WATCH_MAX_SAMPLES", ge=5)
    ai_watch_include_monitoring_trend: bool = Field(
        default=True, alias="AI_WATCH_INCLUDE_MONITORING_TREND"
    )
    ai_watch_trend_samples: int = Field(default=6, alias="AI_WATCH_TREND_SAMPLES", ge=2, le=60)
    ai_watch_include_rule_findings: bool = Field(
        default=True, alias="AI_WATCH_INCLUDE_RULE_FINDINGS"
    )
    ai_watch_min_util_trigger: float = Field(
        default=0.0, alias="AI_WATCH_MIN_UTIL_TRIGGER", ge=0.0, le=100.0
    )
    ai_watch_offline_trigger: bool = Field(default=True, alias="AI_WATCH_OFFLINE_TRIGGER")
    ai_watch_skip_if_unchanged: bool = Field(default=True, alias="AI_WATCH_SKIP_IF_UNCHANGED")
    ai_watch_temperature: float = Field(default=0.2, alias="AI_WATCH_TEMPERATURE", ge=0.0, le=1.0)
    ai_watch_max_tokens: int = Field(default=800, alias="AI_WATCH_MAX_TOKENS", ge=200, le=4000)

    monitoring_enabled: bool = Field(default=True, alias="MONITORING_ENABLED")
    monitoring_interval_seconds: int = Field(default=60, alias="MONITORING_INTERVAL_SECONDS", ge=10)
    monitoring_history_path: Path = Field(
        default=Path("storage/monitoring_history.json"), alias="MONITORING_HISTORY_PATH"
    )
    monitoring_max_samples: int = Field(default=120, alias="MONITORING_MAX_SAMPLES", ge=10)

    credentials_view_enabled: bool = Field(default=False, alias="CREDENTIALS_VIEW_ENABLED")
    ap_ssh_state_path: Path = Field(
        default=Path("storage/ap_ssh_state.json"), alias="AP_SSH_STATE_PATH"
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
