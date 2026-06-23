"""Realistic mock UniFi inventory designed to trigger all optimizer rules."""

from datetime import datetime, timedelta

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

NOW = datetime.now()

MOCK_ACCESS_POINTS: list[AccessPoint] = [
    AccessPoint(
        mac="aa:bb:cc:11:22:01",
        name="AP-Lobby",
        model="U6-Pro",
        state=DeviceState.CONNECTED,
        firmware="7.0.80",
        platform_code="UAP6",
        ip="10.250.0.101",
        client_count=18,
        uptime_seconds=864000,
        health_score=92.0,
        radios=[
            RadioStats(
                band="2.4GHz",
                channel=1,
                channel_width_mhz=20,
                tx_power_dbm=17,
                utilization_pct=45.0,
                noise_dbm=-95.0,
                tx_retries=12,
            ),
            RadioStats(
                band="5GHz",
                channel=36,
                channel_width_mhz=80,
                tx_power_dbm=20,
                utilization_pct=55.0,
                noise_dbm=-100.0,
                tx_retries=8,
            ),
        ],
    ),
    AccessPoint(
        mac="aa:bb:cc:11:22:02",
        name="AP-Conference",
        model="U6-LR",
        state=DeviceState.CONNECTED,
        firmware="7.0.80",
        platform_code="UAP6",
        ip="10.250.0.102",
        client_count=38,
        uptime_seconds=720000,
        health_score=68.0,
        radios=[
            RadioStats(
                band="2.4GHz",
                channel=3,
                channel_width_mhz=40,
                tx_power_dbm=20,
                utilization_pct=88.0,
                noise_dbm=-88.0,
                tx_retries=245,
            ),
            RadioStats(
                band="5GHz",
                channel=52,
                channel_width_mhz=80,
                tx_power_dbm=22,
                utilization_pct=82.0,
                noise_dbm=-92.0,
                tx_retries=180,
                is_dfs=True,
            ),
        ],
    ),
    AccessPoint(
        mac="aa:bb:cc:11:22:03",
        name="AP-Warehouse",
        model="U6-Mesh",
        state=DeviceState.CONNECTED,
        firmware="6.5.55",
        platform_code="UAM6",
        ip="10.250.0.103",
        client_count=22,
        uptime_seconds=500000,
        health_score=75.0,
        radios=[
            RadioStats(
                band="2.4GHz",
                channel=4,
                channel_width_mhz=40,
                tx_power_dbm=18,
                utilization_pct=72.0,
                noise_dbm=-90.0,
                tx_retries=95,
            ),
            RadioStats(
                band="5GHz",
                channel=149,
                channel_width_mhz=80,
                tx_power_dbm=19,
                utilization_pct=60.0,
                noise_dbm=-98.0,
                tx_retries=40,
            ),
        ],
    ),
    AccessPoint(
        mac="aa:bb:cc:11:22:04",
        name="AP-Cafeteria",
        model="U6-Pro",
        state=DeviceState.CONNECTED,
        firmware="7.0.80",
        platform_code="UAP6",
        ip="10.250.0.104",
        client_count=12,
        uptime_seconds=900000,
        health_score=88.0,
        radios=[
            RadioStats(
                band="2.4GHz",
                channel=6,
                channel_width_mhz=20,
                tx_power_dbm=16,
                utilization_pct=35.0,
                noise_dbm=-96.0,
                tx_retries=5,
            ),
            RadioStats(
                band="5GHz",
                channel=100,
                channel_width_mhz=80,
                tx_power_dbm=21,
                utilization_pct=85.0,
                noise_dbm=-91.0,
                tx_retries=210,
                is_dfs=True,
            ),
        ],
    ),
    AccessPoint(
        mac="aa:bb:cc:11:22:05",
        name="AP-Storage",
        model="UAP-AC-Pro",
        state=DeviceState.OFFLINE,
        firmware="6.5.55",
        platform_code="U7PG2",
        ip=None,
        client_count=0,
        uptime_seconds=0,
        health_score=0.0,
        radios=[
            RadioStats(band="2.4GHz", channel=11, channel_width_mhz=20, tx_power_dbm=15),
            RadioStats(band="5GHz", channel=44, channel_width_mhz=80, tx_power_dbm=18),
        ],
    ),
]

MOCK_CLIENTS: list[Client] = [
    Client(
        mac="11:22:33:44:55:01",
        hostname="laptop-alice",
        ap_mac="aa:bb:cc:11:22:02",
        rssi=-68,
        snr=28,
        tx_retries=15,
        vlan=10,
        connected_seconds=3600,
    ),
    Client(
        mac="11:22:33:44:55:02",
        hostname="phone-bob",
        ap_mac="aa:bb:cc:11:22:02",
        rssi=-78,
        snr=14,
        tx_retries=120,
        vlan=10,
        connected_seconds=7200,
    ),
    Client(
        mac="11:22:33:44:55:03",
        hostname="tablet-carol",
        ap_mac="aa:bb:cc:11:22:02",
        rssi=-80,
        snr=12,
        tx_retries=145,
        vlan=10,
        connected_seconds=5400,
    ),
    Client(
        mac="11:22:33:44:55:04",
        hostname="laptop-dave",
        ap_mac="aa:bb:cc:11:22:02",
        rssi=-76,
        snr=16,
        tx_retries=98,
        vlan=10,
        connected_seconds=4800,
    ),
    Client(
        mac="11:22:33:44:55:05",
        hostname="phone-eve",
        ap_mac="aa:bb:cc:11:22:03",
        rssi=-72,
        snr=22,
        tx_retries=55,
        vlan=20,
        connected_seconds=1200,
    ),
    Client(
        mac="11:22:33:44:55:06",
        hostname="iot-sensor-01",
        ap_mac="aa:bb:cc:11:22:03",
        rssi=-79,
        snr=13,
        tx_retries=88,
        vlan=30,
        connected_seconds=86400,
    ),
    Client(
        mac="11:22:33:44:55:07",
        hostname="laptop-frank",
        ap_mac="aa:bb:cc:11:22:01",
        rssi=-65,
        snr=30,
        tx_retries=8,
        vlan=10,
        connected_seconds=900,
    ),
    Client(
        mac="11:22:33:44:55:08",
        hostname="phone-grace",
        ap_mac="aa:bb:cc:11:22:04",
        rssi=-70,
        snr=25,
        tx_retries=12,
        vlan=10,
        connected_seconds=600,
    ),
    Client(
        mac="11:22:33:44:55:09",
        hostname="laptop-henry",
        ap_mac="aa:bb:cc:11:22:01",
        rssi=-77,
        snr=15,
        tx_retries=110,
        vlan=10,
        connected_seconds=14400,
    ),
    Client(
        mac="11:22:33:44:55:10",
        hostname="tablet-iris",
        ap_mac="aa:bb:cc:11:22:04",
        rssi=-82,
        snr=10,
        tx_retries=200,
        vlan=10,
        connected_seconds=18000,
    ),
    Client(
        mac="11:22:33:44:55:11",
        hostname="phone-jack",
        ap_mac="aa:bb:cc:11:22:02",
        rssi=-81,
        snr=11,
        tx_retries=175,
        vlan=10,
        connected_seconds=9600,
    ),
    Client(
        mac="11:22:33:44:55:12",
        hostname="laptop-kate",
        ap_mac="aa:bb:cc:11:22:03",
        rssi=-74,
        snr=18,
        tx_retries=45,
        vlan=10,
        connected_seconds=2400,
    ),
    Client(
        mac="11:22:33:44:55:13",
        hostname="phone-leo",
        ap_mac="aa:bb:cc:11:22:01",
        rssi=-66,
        snr=29,
        tx_retries=6,
        vlan=10,
        connected_seconds=300,
    ),
    Client(
        mac="11:22:33:44:55:14",
        hostname="iot-camera-02",
        ap_mac="aa:bb:cc:11:22:03",
        rssi=-83,
        snr=9,
        tx_retries=220,
        vlan=30,
        connected_seconds=43200,
    ),
    Client(
        mac="11:22:33:44:55:15",
        hostname="laptop-mia",
        ap_mac="aa:bb:cc:11:22:04",
        rssi=-71,
        snr=24,
        tx_retries=20,
        vlan=10,
        connected_seconds=1500,
    ),
    Client(
        mac="11:22:33:44:55:16",
        hostname="phone-noah",
        ap_mac="aa:bb:cc:11:22:02",
        rssi=-79,
        snr=13,
        tx_retries=130,
        vlan=10,
        connected_seconds=6000,
    ),
    Client(
        mac="11:22:33:44:55:17",
        hostname="tablet-olivia",
        ap_mac="aa:bb:cc:11:22:01",
        rssi=-69,
        snr=27,
        tx_retries=10,
        vlan=10,
        connected_seconds=800,
    ),
    Client(
        mac="11:22:33:44:55:18",
        hostname="laptop-paul",
        ap_mac="aa:bb:cc:11:22:04",
        rssi=-84,
        snr=8,
        tx_retries=250,
        vlan=10,
        connected_seconds=20000,
    ),
    Client(
        mac="11:22:33:44:55:19",
        hostname="phone-quinn",
        ap_mac="aa:bb:cc:11:22:03",
        rssi=-73,
        snr=19,
        tx_retries=35,
        vlan=10,
        connected_seconds=1100,
    ),
    Client(
        mac="11:22:33:44:55:20",
        hostname="desktop-wired",
        ap_mac=None,
        rssi=None,
        snr=None,
        tx_retries=None,
        vlan=10,
        is_wired=True,
        connected_seconds=500000,
    ),
]

MOCK_WLANS: list[WlanConfig] = [
    WlanConfig(ssid="Corp-WiFi", enabled=True, band="both", security="WPA2-Enterprise"),
    WlanConfig(ssid="Guest-WiFi", enabled=True, band="both", security="WPA2-Personal"),
    WlanConfig(ssid="IoT-Network", enabled=True, band="2.4GHz", security="WPA2-Personal"),
]

MOCK_EVENTS: list[NetworkEvent] = [
    NetworkEvent(
        timestamp=NOW - timedelta(hours=2),
        severity=Severity.HIGH,
        message="Radar detected on channel 52 — DFS channel switch initiated",
        device_mac="aa:bb:cc:11:22:02",
        event_type="radar_detected",
    ),
    NetworkEvent(
        timestamp=NOW - timedelta(hours=5),
        severity=Severity.CRITICAL,
        message="Device disconnected: AP-Storage",
        device_mac="aa:bb:cc:11:22:05",
        event_type="device_disconnected",
    ),
    NetworkEvent(
        timestamp=NOW - timedelta(hours=1),
        severity=Severity.MEDIUM,
        message="High retry rate detected on AP-Conference 2.4GHz radio",
        device_mac="aa:bb:cc:11:22:02",
        event_type="high_retry",
    ),
]

MOCK_ALARMS: list[NetworkAlarm] = [
    NetworkAlarm(
        timestamp=NOW - timedelta(hours=5),
        severity=Severity.CRITICAL,
        message="Access Point AP-Storage is offline",
        device_mac="aa:bb:cc:11:22:05",
    ),
    NetworkAlarm(
        timestamp=NOW - timedelta(hours=2),
        severity=Severity.HIGH,
        message="DFS radar event on AP-Conference",
        device_mac="aa:bb:cc:11:22:02",
    ),
]

MOCK_SITES: list[dict[str, str]] = [
    {"name": "default", "desc": "Default Site", "_id": "default"},
]

MOCK_MGMT_SETTINGS: dict[str, object] = {
    "_id": "mock-mgmt-1",
    "key": "mgmt",
    "site_id": "default",
    "x_ssh_enabled": True,
    "x_ssh_auth_password_enabled": True,
    "x_ssh_username": "ubnt",
    "x_ssh_password": "mock-device-ssh-password",
    "x_ssh_sha512passwd": (
        "$6$mockhash$abcdefghijklmnopqrstuvwxyz0123456789ABCDEFGHIJKLMNOPQRSTUV"
    ),
}


def get_mock_site_mgmt_settings() -> dict[str, object]:
    return dict(MOCK_MGMT_SETTINGS)


def get_mock_access_points() -> list[AccessPoint]:
    return [ap.model_copy(deep=True) for ap in MOCK_ACCESS_POINTS]


def get_mock_clients() -> list[Client]:
    return [c.model_copy(deep=True) for c in MOCK_CLIENTS]


def get_mock_wlans() -> list[WlanConfig]:
    return [w.model_copy(deep=True) for w in MOCK_WLANS]


def get_mock_events() -> list[NetworkEvent]:
    return [e.model_copy(deep=True) for e in MOCK_EVENTS]


def get_mock_alarms() -> list[NetworkAlarm]:
    return [a.model_copy(deep=True) for a in MOCK_ALARMS]


def get_mock_sites() -> list[dict[str, str]]:
    return [s.copy() for s in MOCK_SITES]
