"""Tests for optimizer rule engine."""

import pytest

from app.config import Settings
from app.mock_data import get_mock_access_points, get_mock_clients, get_mock_events
from app.models import Severity
from app.optimizer import (
    ALL_RULES,
    OptimizerEngine,
    rule_ap_offline,
    rule_client_overload,
    rule_dfs_radar,
    rule_high_channel_util,
    rule_high_retry_rate,
    rule_overlapping_2g,
    rule_roaming_sticky,
    rule_stale_firmware,
    rule_weak_rssi_cluster,
    rule_wide_2g_channel,
)
from app.unifi_client import MockUniFiClient


@pytest.fixture
def settings() -> Settings:
    return Settings(
        UNIFI_MOCK_MODE=True,
        OPTIMIZER_CLIENT_OVERLOAD_THRESHOLD=30,
        OPTIMIZER_CHANNEL_UTIL_THRESHOLD=80,
        OPTIMIZER_WEAK_RSSI_THRESHOLD=-75,
        OPTIMIZER_WEAK_RSSI_MIN_CLIENTS=3,
        OPTIMIZER_HIGH_RETRY_THRESHOLD=100,
        OPTIMIZER_STALE_FIRMWARE_BASELINE="7.0.23",
    )


@pytest.fixture
def aps():
    return get_mock_access_points()


@pytest.fixture
def clients():
    return get_mock_clients()


@pytest.fixture
def events():
    return get_mock_events()


def test_all_rules_registered():
    rule_ids = [r[0] for r in ALL_RULES]
    assert len(rule_ids) == 10
    assert len(set(rule_ids)) == 10


def test_rule_ap_offline(aps, clients, events, settings):
    results = rule_ap_offline(aps, clients, events, settings)
    assert any(r.rule_id == "ap_offline" for r in results)
    offline = [r for r in results if r.rule_id == "ap_offline"]
    assert offline[0].severity == Severity.CRITICAL
    assert offline[0].confidence_score >= 0.9


def test_rule_high_channel_util(aps, clients, events, settings):
    results = rule_high_channel_util(aps, clients, events, settings)
    assert len(results) >= 2
    assert all(r.rule_id == "high_channel_util" for r in results)
    assert all(r.severity == Severity.HIGH for r in results)


def test_rule_client_overload(aps, clients, events, settings):
    results = rule_client_overload(aps, clients, events, settings)
    assert any(r.rule_id == "client_overload" for r in results)
    assert any("AP-Conference" in r.affected_device for r in results)


def test_rule_stale_firmware(aps, clients, events, settings):
    results = rule_stale_firmware(aps, clients, events, settings)
    assert any(r.rule_id == "stale_firmware" for r in results)
    assert any("AP-Warehouse" in r.affected_device for r in results)
    warehouse = next(r for r in results if "AP-Warehouse" in r.affected_device)
    assert warehouse.evidence["latest_firmware"] == "7.0.80"
    assert warehouse.evidence["download_url"]
    assert warehouse.evidence["platform_code"] == "UAM6"


def test_rule_weak_rssi_cluster(aps, clients, events, settings):
    results = rule_weak_rssi_cluster(aps, clients, events, settings)
    assert any(r.rule_id == "weak_rssi_cluster" for r in results)


def test_rule_overlapping_2g(aps, clients, events, settings):
    results = rule_overlapping_2g(aps, clients, events, settings)
    assert len(results) >= 1
    assert results[0].rule_id == "overlapping_2g"
    assert results[0].severity == Severity.HIGH


def test_rule_wide_2g_channel(aps, clients, events, settings):
    results = rule_wide_2g_channel(aps, clients, events, settings)
    assert len(results) >= 2
    assert all(r.rule_id == "wide_2g_channel" for r in results)


def test_rule_dfs_radar(aps, clients, events, settings):
    results = rule_dfs_radar(aps, clients, events, settings)
    assert any(r.rule_id == "dfs_radar" for r in results)
    radar = [r for r in results if "radar" in r.finding.lower() or "DFS" in r.finding]
    assert len(radar) >= 1


def test_rule_high_retry_rate(aps, clients, events, settings):
    results = rule_high_retry_rate(aps, clients, events, settings)
    assert any(r.rule_id == "high_retry_rate" for r in results)


def test_rule_roaming_sticky(aps, clients, events, settings):
    results = rule_roaming_sticky(aps, clients, events, settings)
    assert any(r.rule_id == "roaming_sticky" for r in results)


def test_optimizer_engine_analyze(settings):
    client = MockUniFiClient(settings)
    engine = OptimizerEngine(client, settings)
    result = engine.analyze()
    assert result.source == "mock"
    assert len(result.recommendations) >= 8
    assert len(result.rules_evaluated) == 10
    rule_ids_found = {r.rule_id for r in result.recommendations}
    expected = {
        "ap_offline",
        "high_channel_util",
        "client_overload",
        "stale_firmware",
        "weak_rssi_cluster",
        "overlapping_2g",
        "wide_2g_channel",
        "dfs_radar",
        "high_retry_rate",
        "roaming_sticky",
    }
    assert expected.issubset(rule_ids_found)


def test_optimizer_report_aggregation(settings):
    client = MockUniFiClient(settings)
    engine = OptimizerEngine(client, settings)
    report = engine.build_report()
    assert report.summary.total_aps == 5
    assert report.summary.total_clients == 20
    assert report.summary.offline_aps >= 1
    assert sum(report.summary.recommendations_by_severity.values()) == len(report.recommendations)
    assert len(report.top_findings) <= 10
