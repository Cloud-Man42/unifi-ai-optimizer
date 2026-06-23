"""UniFi Network Application legacy API adapter (self-hosted :8443)."""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, Protocol
from urllib.parse import urljoin

import httpx

from app.config import Settings
from app.firmware_catalog import resolve_platform_code
from app.mock_data import (
    get_mock_access_points,
    get_mock_alarms,
    get_mock_clients,
    get_mock_events,
    get_mock_site_mgmt_settings,
    get_mock_sites,
    get_mock_wlans,
)
from app.models import (
    AccessPoint,
    Client,
    DeviceState,
    NetworkAlarm,
    NetworkEvent,
    RadioStats,
    Severity,
    WlanConfig,
)

logger = logging.getLogger(__name__)


class UniFiError(Exception):
    """Base UniFi adapter error."""


class UniFiAuthError(UniFiError):
    """Authentication failed."""


class UniFiConnectionError(UniFiError):
    """Connection to controller failed."""


class UniFiClientProtocol(Protocol):
    @property
    def source(self) -> str: ...

    @property
    def is_connected(self) -> bool: ...

    def login(self) -> None: ...

    def logout(self) -> None: ...

    def get_sites(self) -> list[dict[str, Any]]: ...

    def get_access_points(self) -> list[AccessPoint]: ...

    def get_site_mgmt_settings(self) -> dict[str, Any]: ...

    def get_clients(self) -> list[Client]: ...

    def get_wlans(self) -> list[WlanConfig]: ...

    def get_events(self) -> list[NetworkEvent]: ...

    def get_alarms(self) -> list[NetworkAlarm]: ...

    def check_reachable(self) -> bool: ...

    def get_device_config_by_mac(self, mac: str) -> dict[str, Any]: ...

    def update_device_config(self, device_id: str, payload: dict[str, Any]) -> dict[str, Any]: ...

    def upgrade_device_external(self, mac: str, firmware_url: str) -> dict[str, Any]: ...


from app.firmware_utils import compare_firmware
def _normalize_state(raw: dict[str, Any]) -> DeviceState:
    state = raw.get("state", 0)
    if isinstance(state, int):
        if state == 1:
            return DeviceState.CONNECTED
        return DeviceState.OFFLINE
    text = str(state).lower()
    if text in {"connected", "1", "online"}:
        return DeviceState.CONNECTED
    if text in {"disconnected", "0", "offline"}:
        return DeviceState.OFFLINE
    return DeviceState.UNKNOWN


def _parse_optional_int(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return None
        if stripped.isdigit():
            return int(stripped)
        if stripped.endswith("MHz"):
            mhz = stripped.replace("MHz", "").strip()
            if mhz.isdigit():
                return int(mhz)
        digits = "".join(ch for ch in stripped if ch.isdigit())
        if digits:
            return int(digits)
    return None


def _parse_unifi_timestamp(value: Any) -> datetime:
    if value is None:
        return datetime.now()
    if isinstance(value, (int, float)):
        ts = float(value)
        if ts > 1e12:
            ts /= 1000.0
        try:
            return datetime.fromtimestamp(ts)
        except (OSError, OverflowError, ValueError):
            return datetime.now()
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return datetime.now()
        if stripped.isdigit():
            return _parse_unifi_timestamp(int(stripped))
        try:
            return datetime.fromisoformat(stripped.replace("Z", "+00:00"))
        except ValueError:
            return datetime.now()
    return datetime.now()


def _normalize_band_label(band: Any) -> str:
    if isinstance(band, (int, float)):
        if band == 2:
            return "2.4 GHz"
        if band == 5:
            return "5 GHz"
        if band == 6:
            return "6 GHz"
        return str(band)
    text = str(band or "unknown").strip().lower()
    if text in {"ng", "2g", "2.4", "2.4ghz", "2.4 ghz"}:
        return "2.4 GHz"
    if text in {"na", "5g", "5ghz", "5 ghz"}:
        return "5 GHz"
    if text in {"6e", "6ghz", "6 ghz"}:
        return "6 GHz"
    if text.endswith("ghz") and " " not in text:
        return text.replace("ghz", " GHz")
    return str(band)


def _index_radio_stats(device: dict[str, Any]) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    by_name: dict[str, dict[str, Any]] = {}
    by_band: dict[str, dict[str, Any]] = {}
    for entry in device.get("radio_table_stats") or []:
        if not isinstance(entry, dict):
            continue
        name = entry.get("name")
        if isinstance(name, str) and name:
            by_name[name] = entry
        band = entry.get("radio") or entry.get("band")
        if isinstance(band, str) and band and band not in by_band:
            by_band[band] = entry
    return by_name, by_band


def _parse_utilization_pct(*sources: dict[str, Any] | None) -> float | None:
    for source in sources:
        if not source:
            continue
        for key in ("cu_total", "airtime_avg", "cu_total_avg", "channel_utilization"):
            value = source.get(key)
            if value is None:
                continue
            try:
                parsed = float(value)
            except (TypeError, ValueError):
                continue
            if parsed < 0:
                continue
            return parsed
    return None


def _build_radio_stats(radio: dict[str, Any], stats: dict[str, Any] | None) -> RadioStats:
    band = _normalize_band_label(radio.get("band") or radio.get("radio") or "unknown")
    channel = _parse_optional_int(radio.get("channel"))
    if channel is None and stats is not None:
        channel = _parse_optional_int(stats.get("channel") or stats.get("last_channel"))
    width = _parse_optional_int(radio.get("ht") or radio.get("channel_width"))
    tx_power = _parse_optional_int(radio.get("tx_power"))
    if tx_power is None and stats is not None:
        tx_power = _parse_optional_int(stats.get("tx_power"))
    if tx_power is None and isinstance(radio.get("tx_power_mode"), str):
        tx_power = _parse_optional_int(radio.get("tx_power_mode"))
    utilization = _parse_utilization_pct(stats, radio)
    noise = radio.get("noise") or radio.get("nf")
    if stats is not None and noise is None:
        noise = stats.get("noise") or stats.get("nf")
    retries = _parse_optional_int(radio.get("tx_retries") or radio.get("retry"))
    if retries is None and stats is not None:
        retries = _parse_optional_int(stats.get("tx_retries") or stats.get("retry"))
    is_dfs = bool(radio.get("is_dfs") or radio.get("dfs"))
    if channel is not None and channel in {
        52, 56, 60, 64, 100, 104, 108, 112, 116, 120, 124, 128, 132, 136, 140,
    }:
        is_dfs = True
    return RadioStats(
        band=band,
        channel=channel,
        channel_width_mhz=width,
        tx_power_dbm=tx_power,
        utilization_pct=utilization,
        noise_dbm=float(noise) if noise is not None else None,
        tx_retries=retries,
        is_dfs=is_dfs,
    )


def _extract_radio_stats(device: dict[str, Any]) -> list[RadioStats]:
    stats_by_name, stats_by_band = _index_radio_stats(device)
    radios: list[RadioStats] = []
    seen_names: set[str] = set()
    radio_table = device.get("radio_table") or []
    for radio in radio_table:
        if not isinstance(radio, dict):
            continue
        radio_name = radio.get("name")
        stats = stats_by_name.get(radio_name) if isinstance(radio_name, str) else None
        if stats is None:
            band_key = radio.get("radio") or radio.get("band")
            if isinstance(band_key, str):
                stats = stats_by_band.get(band_key)
        if isinstance(radio_name, str):
            seen_names.add(radio_name)
        radios.append(_build_radio_stats(radio, stats))

    if radios:
        return radios

    for stats in device.get("radio_table_stats") or []:
        if not isinstance(stats, dict):
            continue
        name = stats.get("name")
        if isinstance(name, str) and name in seen_names:
            continue
        radios.append(
            _build_radio_stats(
                {
                    "name": stats.get("name"),
                    "radio": stats.get("radio") or stats.get("band"),
                    "channel": stats.get("channel") or stats.get("last_channel"),
                    "ht": stats.get("ht") or stats.get("channel_width"),
                    "tx_power": stats.get("tx_power"),
                },
                stats,
            )
        )
    return radios


def _extract_device_ip(device: dict[str, Any]) -> str | None:
    for key in ("ip", "connect_ip", "lan_ip"):
        value = device.get(key)
        if value:
            return str(value)
    return None


def _normalize_access_point(device: dict[str, Any]) -> AccessPoint | None:
    if device.get("type") != "uap" and not device.get("model", "").startswith("U"):
        if "uap" not in str(device.get("model", "")).lower() and device.get("type") not in {
            "uap",
            None,
        }:
            pass
    model = device.get("model") or "Unknown"
    if device.get("type") not in {"uap", None} and "ap" not in model.lower() and "u6" not in model.lower() and "uap" not in model.lower():
        return None
    board_rev = device.get("board_rev")
    platform_code = resolve_platform_code(model, str(board_rev) if board_rev else None)
    state = _normalize_state(device)
    return AccessPoint(
        mac=device.get("mac", "unknown"),
        name=device.get("name") or device.get("hostname") or device.get("mac", "unknown"),
        model=model,
        state=state,
        firmware=device.get("version") or device.get("fw_version") or "unknown",
        platform_code=platform_code,
        ip=_extract_device_ip(device),
        client_count=int(device.get("num_sta") or device.get("client_count") or 0),
        uptime_seconds=int(device.get("uptime") or 0) or None,
        health_score=float(device.get("satisfaction") or device.get("health") or 0) or None,
        radios=_extract_radio_stats(device),
    )


def _normalize_client(sta: dict[str, Any]) -> Client:
    return Client(
        mac=sta.get("mac", "unknown"),
        hostname=sta.get("hostname") or sta.get("name") or sta.get("oui"),
        ap_mac=sta.get("ap_mac") or sta.get("last_uplink_name"),
        rssi=int(sta["rssi"]) if sta.get("rssi") is not None else None,
        snr=int(sta["signal"]) if sta.get("signal") is not None else None,
        tx_retries=int(sta["tx_retries"]) if sta.get("tx_retries") is not None else None,
        vlan=int(sta["vlan"]) if sta.get("vlan") is not None else None,
        is_wired=bool(sta.get("is_wired")),
        connected_seconds=int(sta["uptime"]) if sta.get("uptime") is not None else None,
    )


def _normalize_wlan(wlan: dict[str, Any]) -> WlanConfig:
    return WlanConfig(
        ssid=wlan.get("name") or wlan.get("ssid") or "unknown",
        enabled=bool(wlan.get("enabled", True)),
        band=wlan.get("wlan_band") or wlan.get("band"),
        security=wlan.get("security") or wlan.get("x_passphrase") and "WPA2" or None,
    )


def _normalize_event(event: dict[str, Any]) -> NetworkEvent:
    timestamp = _parse_unifi_timestamp(event.get("time") or event.get("datetime"))
    msg = event.get("msg") or event.get("message") or str(event)
    sev = Severity.MEDIUM
    msg_lower = msg.lower()
    if "critical" in msg_lower or "offline" in msg_lower:
        sev = Severity.CRITICAL
    elif "radar" in msg_lower or "dfs" in msg_lower:
        sev = Severity.HIGH
    return NetworkEvent(
        timestamp=timestamp,
        severity=sev,
        message=msg,
        device_mac=event.get("ap") or event.get("mac"),
        event_type=event.get("key") or event.get("type"),
    )


def _normalize_alarm(alarm: dict[str, Any]) -> NetworkAlarm:
    timestamp = _parse_unifi_timestamp(alarm.get("datetime") or alarm.get("time"))
    msg = alarm.get("msg") or alarm.get("message") or str(alarm)
    return NetworkAlarm(
        timestamp=timestamp,
        severity=Severity.HIGH,
        message=msg,
        device_mac=alarm.get("ap_mac") or alarm.get("mac"),
    )


class MockUniFiClient:
    """Returns fixture data without network calls."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._connected = True

    @property
    def source(self) -> str:
        return "mock"

    @property
    def is_connected(self) -> bool:
        return self._connected

    def login(self) -> None:
        self._connected = True
        logger.info("Mock UniFi login (no-op)")

    def logout(self) -> None:
        self._connected = False
        logger.info("Mock UniFi logout (no-op)")

    def get_sites(self) -> list[dict[str, Any]]:
        return get_mock_sites()

    def get_access_points(self) -> list[AccessPoint]:
        return get_mock_access_points()

    def get_site_mgmt_settings(self) -> dict[str, Any]:
        return get_mock_site_mgmt_settings()

    def get_clients(self) -> list[Client]:
        return get_mock_clients()

    def get_wlans(self) -> list[WlanConfig]:
        return get_mock_wlans()

    def get_events(self) -> list[NetworkEvent]:
        return get_mock_events()

    def get_alarms(self) -> list[NetworkAlarm]:
        return get_mock_alarms()

    def check_reachable(self) -> bool:
        return True

    def get_device_config_by_mac(self, mac: str) -> dict[str, Any]:
        for ap in get_mock_access_points():
            if ap.mac.lower() == mac.lower():
                return {
                    "_id": f"mock-{ap.mac.replace(':', '')}",
                    "mac": ap.mac,
                    "name": ap.name,
                    "model": ap.model,
                    "version": ap.firmware,
                    "state": 1 if ap.state == DeviceState.CONNECTED else 0,
                    "radio_table": [
                        radio.model_dump(mode="json") | {
                            "name": f"wifi{idx}",
                            "radio": "ng" if radio.band.startswith("2.4") else "na",
                            "ht": str(radio.channel_width_mhz or 20),
                        }
                        for idx, radio in enumerate(ap.radios)
                    ],
                }
        raise UniFiError(f"Device with MAC '{mac}' not found")

    def update_device_config(self, device_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        return {"device_id": device_id, "mock_applied": True, "payload": payload}

    def upgrade_device_external(self, mac: str, firmware_url: str) -> dict[str, Any]:
        return {"result": "ok", "mac": mac, "url": firmware_url, "mock": True}


class LegacyUniFiClient:
    """Self-hosted UniFi Network Application legacy API client."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client: httpx.Client | None = None
        self._connected = False
        base = settings.unifi_base_url.rstrip("/")
        if not base.endswith("/api"):
            base = f"{base}/api"
        self._base_url = f"{base}/"

    @property
    def source(self) -> str:
        return "live"

    @property
    def is_connected(self) -> bool:
        return self._connected

    def _ensure_client(self) -> httpx.Client:
        if self._client is None:
            self._client = httpx.Client(
                base_url=self._base_url,
                verify=self._settings.unifi_verify_ssl,
                timeout=self._settings.unifi_timeout_seconds,
                follow_redirects=True,
            )
        return self._client

    def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        client = self._ensure_client()
        try:
            response = client.request(method, path.lstrip("/"), **kwargs)
        except httpx.RequestError as exc:
            raise UniFiConnectionError(f"Failed to connect to UniFi controller: {exc}") from exc
        if response.status_code == 401:
            raise UniFiAuthError("UniFi authentication failed or session expired")
        if response.status_code >= 400:
            raise UniFiError(f"UniFi API error {response.status_code}: {response.text[:200]}")
        try:
            return response.json()
        except ValueError as exc:
            raise UniFiError("Invalid JSON response from UniFi controller") from exc

    def login(self) -> None:
        if not self._settings.unifi_username or not self._settings.unifi_password:
            raise UniFiAuthError("UNIFI_USERNAME and UNIFI_PASSWORD must be set for live mode")
        payload = {
            "username": self._settings.unifi_username,
            "password": self._settings.unifi_password,
        }
        self._request("POST", "login", json=payload)
        self._connected = True
        logger.info("UniFi login successful", extra={"extra_fields": {"site": self._settings.unifi_site}})

    def logout(self) -> None:
        if self._connected:
            try:
                self._request("POST", "logout")
            except UniFiError:
                logger.warning("UniFi logout failed (session may have expired)")
        self._connected = False
        if self._client:
            self._client.close()
            self._client = None

    def _site_path(self, resource: str) -> str:
        return f"s/{self._settings.unifi_site}/{resource}"

    def get_sites(self) -> list[dict[str, Any]]:
        data = self._request("GET", "self/sites")
        if isinstance(data, dict):
            return data.get("data", [])
        return data if isinstance(data, list) else []

    def get_access_points(self) -> list[AccessPoint]:
        data = self._request("GET", self._site_path("stat/device"))
        devices = data.get("data", []) if isinstance(data, dict) else data
        aps: list[AccessPoint] = []
        for device in devices:
            if not isinstance(device, dict):
                continue
            ap = _normalize_access_point(device)
            if ap is not None:
                aps.append(ap)
        return aps

    def get_site_mgmt_settings(self) -> dict[str, Any]:
        data = self._request("GET", self._site_path("rest/setting"))
        settings_list = data.get("data", []) if isinstance(data, dict) else data
        mgmt: dict[str, Any] | None = None
        if isinstance(settings_list, list):
            for item in settings_list:
                if isinstance(item, dict) and item.get("key") == "mgmt":
                    mgmt = item
                    break
        if mgmt is None:
            raise UniFiError("Site management settings (mgmt) not found")

        setting_id = mgmt.get("_id")
        if setting_id:
            detail = self._request("GET", self._site_path(f"rest/setting/mgmt/{setting_id}"))
            detail_list = detail.get("data", []) if isinstance(detail, dict) else detail
            if isinstance(detail_list, list) and detail_list and isinstance(detail_list[0], dict):
                return detail_list[0]
        return mgmt

    def get_device_config_by_mac(self, mac: str) -> dict[str, Any]:
        data = self._request("POST", self._site_path("stat/device"), json={"macs": [mac]})
        devices = data.get("data", []) if isinstance(data, dict) else data
        for device in devices:
            if isinstance(device, dict) and device.get("mac", "").lower() == mac.lower():
                return device
        raise UniFiError(f"Device with MAC '{mac}' not found")

    def update_device_config(self, device_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request("PUT", self._site_path(f"rest/device/{device_id}"), json=payload)

    def upgrade_device_external(self, mac: str, firmware_url: str) -> dict[str, Any]:
        payload = {"cmd": "upgrade-external", "mac": mac, "url": firmware_url}
        return self._request("POST", self._site_path("cmd/devmgr"), json=payload)

    def get_clients(self) -> list[Client]:
        data = self._request("GET", self._site_path("stat/sta"))
        stations = data.get("data", []) if isinstance(data, dict) else data
        return [_normalize_client(sta) for sta in stations if isinstance(sta, dict)]

    def get_wlans(self) -> list[WlanConfig]:
        data = self._request("GET", self._site_path("rest/wlanconf"))
        wlans = data.get("data", []) if isinstance(data, dict) else data
        return [_normalize_wlan(w) for w in wlans if isinstance(w, dict)]

    def get_events(self) -> list[NetworkEvent]:
        try:
            data = self._request("GET", self._site_path("stat/event"))
            events = data.get("data", []) if isinstance(data, dict) else data
            return [_normalize_event(e) for e in events if isinstance(e, dict)]
        except UniFiError:
            logger.warning("Failed to fetch UniFi events")
            return []

    def get_alarms(self) -> list[NetworkAlarm]:
        try:
            data = self._request("GET", self._site_path("list/alarm"))
            alarms = data.get("data", []) if isinstance(data, dict) else data
            return [_normalize_alarm(a) for a in alarms if isinstance(a, dict)]
        except UniFiError:
            logger.warning("Failed to fetch UniFi alarms")
            return []

    def check_reachable(self) -> bool:
        try:
            client = self._ensure_client()
            response = client.get("self/sites")
            return response.status_code < 500
        except httpx.RequestError:
            return False


def create_unifi_client(settings: Settings) -> UniFiClientProtocol:
    if settings.unifi_mock_mode:
        return MockUniFiClient(settings)
    return LegacyUniFiClient(settings)


