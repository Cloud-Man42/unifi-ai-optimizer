"""Unit tests for UniFi adapter normalization and error handling."""

import httpx
import pytest

from app.config import Settings
from app.models import DeviceState
from app.unifi_client import (
    LegacyUniFiClient,
    MockUniFiClient,
    UniFiAuthError,
    UniFiConnectionError,
    UniFiError,
    _normalize_event,
    compare_firmware,
    create_unifi_client,
)


class FakeResponse:
    def __init__(self, status_code: int, payload=None, text: str = "") -> None:
        self.status_code = status_code
        self._payload = payload
        self.text = text

    def json(self):
        if isinstance(self._payload, Exception):
            raise self._payload
        return self._payload


class FakeHttpClient:
    def __init__(self, response: FakeResponse | Exception) -> None:
        self.response = response
        self.requests: list[tuple[str, str]] = []

    def request(self, method: str, path: str, **_kwargs):
        self.requests.append((method, path))
        if isinstance(self.response, Exception):
            raise self.response
        return self.response

    def get(self, path: str):
        return self.request("GET", path)


def test_create_unifi_client_uses_mock_mode_by_default():
    client = create_unifi_client(Settings(UNIFI_MOCK_MODE=True))

    assert isinstance(client, MockUniFiClient)
    assert client.source == "mock"
    assert client.check_reachable() is True


def test_create_unifi_client_uses_legacy_client_in_live_mode():
    client = create_unifi_client(Settings(UNIFI_MOCK_MODE=False))

    assert isinstance(client, LegacyUniFiClient)
    assert client.source == "live"


@pytest.mark.parametrize(
    ("version", "baseline", "expected"),
    [
        ("7.0.80", "7.0.23", 1),
        ("7.0.23", "7.0.23", 0),
        ("6.5.55", "7.0.23", -1),
        ("unknown", "7.0.23", -1),
    ],
)
def test_compare_firmware(version, baseline, expected):
    assert compare_firmware(version, baseline) == expected


def test_legacy_login_requires_credentials():
    client = LegacyUniFiClient(
        Settings(UNIFI_MOCK_MODE=False, UNIFI_USERNAME="", UNIFI_PASSWORD="")
    )

    with pytest.raises(UniFiAuthError):
        client.login()


def test_request_maps_401_to_auth_error(monkeypatch):
    client = LegacyUniFiClient(Settings(UNIFI_MOCK_MODE=False))
    fake = FakeHttpClient(FakeResponse(401, {"meta": {"rc": "error"}}))
    monkeypatch.setattr(client, "_ensure_client", lambda: fake)

    with pytest.raises(UniFiAuthError):
        client._request("GET", "self/sites")


def test_request_maps_http_error_to_unifi_error(monkeypatch):
    client = LegacyUniFiClient(Settings(UNIFI_MOCK_MODE=False))
    fake = FakeHttpClient(FakeResponse(500, {"error": "boom"}, text="boom"))
    monkeypatch.setattr(client, "_ensure_client", lambda: fake)

    with pytest.raises(UniFiError) as exc:
        client._request("GET", "self/sites")

    assert "500" in str(exc.value)


def test_request_maps_network_error_to_connection_error(monkeypatch):
    client = LegacyUniFiClient(Settings(UNIFI_MOCK_MODE=False))
    request = httpx.Request("GET", "https://controller/api/self/sites")
    fake = FakeHttpClient(httpx.ConnectTimeout("timeout", request=request))
    monkeypatch.setattr(client, "_ensure_client", lambda: fake)

    with pytest.raises(UniFiConnectionError):
        client._request("GET", "self/sites")


def test_request_maps_invalid_json_to_unifi_error(monkeypatch):
    client = LegacyUniFiClient(Settings(UNIFI_MOCK_MODE=False))
    fake = FakeHttpClient(FakeResponse(200, ValueError("bad json")))
    monkeypatch.setattr(client, "_ensure_client", lambda: fake)

    with pytest.raises(UniFiError) as exc:
        client._request("GET", "self/sites")

    assert "Invalid JSON" in str(exc.value)


def test_get_access_points_normalizes_and_filters_non_ap_devices(monkeypatch):
    payload = {
        "data": [
            {
                "type": "uap",
                "mac": "aa:bb:cc:11:22:01",
                "name": "AP-Test",
                "model": "U6-Pro",
                "state": 1,
                "version": "7.0.80",
                "num_sta": 4,
                "radio_table": [
                    {
                        "band": "2.4GHz",
                        "channel": 6,
                        "ht": "20MHz",
                        "cu_total": 42,
                        "noise": -95,
                        "tx_retries": 3,
                    }
                ],
            },
            {"type": "usw", "mac": "aa:bb:cc:11:22:99", "model": "USW-24"},
        ]
    }
    client = LegacyUniFiClient(Settings(UNIFI_MOCK_MODE=False))
    fake = FakeHttpClient(FakeResponse(200, payload))
    monkeypatch.setattr(client, "_ensure_client", lambda: fake)

    aps = client.get_access_points()

    assert len(aps) == 1
    assert aps[0].name == "AP-Test"
    assert aps[0].state == DeviceState.CONNECTED
    assert aps[0].radios[0].channel == 6


def test_get_access_points_handles_auto_channel_and_width(monkeypatch):
    payload = {
        "data": [
            {
                "type": "uap",
                "mac": "aa:bb:cc:11:22:02",
                "name": "AP-Auto",
                "model": "U6-Pro",
                "state": 1,
                "version": "7.0.80",
                "num_sta": 2,
                "radio_table": [
                    {
                        "band": "2.4GHz",
                        "channel": "auto",
                        "ht": "auto",
                        "cu_total": 15,
                    },
                    {
                        "band": "5GHz",
                        "channel": 36,
                        "ht": "VHT40",
                        "cu_total": 22,
                    },
                ],
            }
        ]
    }
    client = LegacyUniFiClient(Settings(UNIFI_MOCK_MODE=False))
    fake = FakeHttpClient(FakeResponse(200, payload))
    monkeypatch.setattr(client, "_ensure_client", lambda: fake)

    aps = client.get_access_points()

    assert len(aps) == 1
    assert aps[0].radios[0].channel is None
    assert aps[0].radios[0].channel_width_mhz is None
    assert aps[0].radios[1].channel == 36
    assert aps[0].radios[1].channel_width_mhz == 40


def test_normalize_event_accepts_millisecond_timestamp():
    event = _normalize_event({"time": 1781089127123, "msg": "AP adopted"})
    assert event.timestamp.year >= 2020
    assert event.timestamp.year < 2100


def test_normalize_event_accepts_second_timestamp():
    event = _normalize_event({"time": 1781089127, "msg": "AP adopted"})
    assert event.timestamp.year >= 2020
    assert event.timestamp.year < 2100


def test_get_access_points_uses_radio_table_stats_for_utilization(monkeypatch):
    payload = {
        "data": [
            {
                "type": "uap",
                "mac": "aa:bb:cc:11:22:03",
                "name": "AP-Live",
                "model": "U7P",
                "state": 1,
                "version": "7.0.80",
                "num_sta": 2,
                "radio_table": [
                    {"name": "wifi0", "radio": "na", "channel": 48, "ht": "40"},
                    {"name": "wifi1", "radio": "ng", "channel": 4, "ht": "20"},
                ],
                "radio_table_stats": [
                    {"name": "wifi0", "radio": "na", "channel": 48, "cu_total": 10},
                    {"name": "wifi1", "radio": "ng", "channel": 4, "cu_total": 13},
                ],
            }
        ]
    }
    client = LegacyUniFiClient(Settings(UNIFI_MOCK_MODE=False))
    fake = FakeHttpClient(FakeResponse(200, payload))
    monkeypatch.setattr(client, "_ensure_client", lambda: fake)

    aps = client.get_access_points()

    assert len(aps) == 1
    assert aps[0].radios[0].utilization_pct == 10.0
    assert aps[0].radios[1].utilization_pct == 13.0
    assert aps[0].radios[0].band == "5 GHz"
