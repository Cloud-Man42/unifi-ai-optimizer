"""Tests for background monitoring and metrics API."""

import os
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import app
from app.monitoring import build_snapshot, monitoring_service
from app.mock_data import get_mock_access_points
from app.models import ControllerPublic, DeviceState


@pytest.fixture
def monitoring_client(tmp_path) -> TestClient:
    os.environ["MONITORING_ENABLED"] = "true"
    os.environ["MONITORING_INTERVAL_SECONDS"] = "60"
    os.environ["MONITORING_HISTORY_PATH"] = str(tmp_path / "monitoring_history.json")
    get_settings.cache_clear()
    monitoring_service._store._controllers.clear()
    monitoring_service._store._last_poll_at = None
    monitoring_service._store.configure(get_settings())
    with TestClient(app) as client:
        yield client
    os.environ["MONITORING_ENABLED"] = "false"
    get_settings.cache_clear()


def test_build_snapshot_aggregates_ap_metrics():
    controller = ControllerPublic(
        id="default",
        name="Default UniFi Controller",
        base_url="https://controller:8443",
        site="default",
        verify_ssl=False,
        mock_mode=True,
        enabled=True,
        created_at=datetime.now(),
        updated_at=datetime.now(),
    )
    aps = get_mock_access_points()
    snapshot = build_snapshot(controller, aps)

    assert snapshot.total_aps == len(aps)
    assert snapshot.total_clients == sum(ap.client_count for ap in aps)
    assert snapshot.connected_aps >= 0
    assert len(snapshot.access_points) == len(aps)
    assert snapshot.access_points[0].state in DeviceState


def test_monitoring_poll_records_history(monitoring_client: TestClient):
    response = monitoring_client.post("/monitoring/poll")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"]["enabled"] is True
    assert payload["status"]["interval_seconds"] == 60
    assert len(payload["snapshots"]) >= 1
    assert payload["snapshots"][0]["total_aps"] >= 1


def test_monitoring_controller_history_endpoint(monitoring_client: TestClient):
    monitoring_client.post("/monitoring/poll")
    response = monitoring_client.get("/monitoring/controllers/default?limit=10")
    assert response.status_code == 200
    payload = response.json()
    assert payload["latest"] is not None
    assert len(payload["history"]) >= 1
    assert payload["latest"]["controller_id"] == "default"


def test_monitoring_live_returns_latest_snapshots(monitoring_client: TestClient):
    monitoring_client.post("/monitoring/poll")
    response = monitoring_client.get("/monitoring/live")
    assert response.status_code == 200
    payload = response.json()
    assert len(payload["snapshots"]) >= 1


def test_monitoring_unknown_controller_returns_404(monitoring_client: TestClient):
    response = monitoring_client.get("/monitoring/controllers/missing-id")
    assert response.status_code == 404


def test_monitoring_poll_disabled_returns_503(client: TestClient):
    response = client.post("/monitoring/poll")
    assert response.status_code == 503


def test_monitoring_status_reports_interval(client: TestClient):
    response = client.get("/monitoring/status")
    assert response.status_code == 200
    payload = response.json()
    assert payload["enabled"] is False
    assert payload["interval_seconds"] == 60
