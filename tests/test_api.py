"""Tests for FastAPI endpoints."""

import json

from app.config import get_settings


def test_root(client):
    response = client.get("/")
    assert response.status_code == 200
    data = response.json()
    assert data["name"] == "UniFi AI Optimizer"
    assert data["version"] == "0.1.0"
    assert data["mode"] == "mock"
    assert data["unifi_connected"] is True


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["mock_mode"] is True
    assert data["unifi_reachable"] is True


def test_inventory_aps_mock(client):
    response = client.get("/inventory/aps")
    assert response.status_code == 200
    data = response.json()
    assert data["source"] == "mock"
    assert data["count"] >= 1
    assert len(data["items"]) >= 1
    assert "mac" in data["items"][0]
    assert "name" in data["items"][0]


def test_inventory_clients_mock(client):
    response = client.get("/inventory/clients")
    assert response.status_code == 200
    data = response.json()
    assert data["source"] == "mock"
    assert data["count"] >= 1


def test_optimizer_analyze(client):
    response = client.get("/optimizer/analyze")
    assert response.status_code == 200
    data = response.json()
    assert "recommendations" in data
    assert len(data["recommendations"]) >= 1
    rec = data["recommendations"][0]
    assert "rule_id" in rec
    assert "severity" in rec
    assert "confidence_score" in rec
    assert rec["approval_required"] is True


def test_optimizer_report(client):
    response = client.get("/optimizer/report")
    assert response.status_code == 200
    data = response.json()
    assert "summary" in data
    assert data["summary"]["total_aps"] >= 1


def test_actions_propose_and_execute_disabled(client):
    analyze = client.get("/optimizer/analyze")
    assert analyze.status_code == 200
    rec_id = analyze.json()["recommendations"][0]["id"]

    propose = client.post("/actions/propose", json={"recommendation_id": rec_id})
    assert propose.status_code == 200
    proposal = propose.json()
    assert proposal["status"] == "pending_approval"
    assert proposal["approval_required"] is True

    execute = client.post("/actions/execute", json={"proposal_id": proposal["id"]})
    assert execute.status_code == 403
    assert "disabled" in execute.json()["detail"].lower()


def test_actions_execute_unknown_proposal(client):
    response = client.post("/actions/execute", json={"proposal_id": "nonexistent-id"})
    assert response.status_code == 404


def test_firmware_inventory_endpoint(client):
    response = client.get("/controllers/default/firmware/inventory")
    assert response.status_code == 200
    data = response.json()
    assert data["controller_id"] == "default"
    assert data["source"] == "mock"
    assert data["upgrade_available_count"] >= 1
    warehouse = next(item for item in data["items"] if item["name"] == "AP-Warehouse")
    assert warehouse["upgrade_state"] == "upgrade_available"
    assert warehouse["can_upgrade"] is True


def test_firmware_upgrade_selected_disabled(client):
    response = client.post(
        "/firmware/upgrade-selected",
        json={"controller_id": "default", "macs": ["aa:bb:cc:11:22:03"]},
    )
    assert response.status_code == 403
    assert "disabled" in response.json()["detail"].lower()


def test_firmware_auto_upgrade_status(client):
    response = client.get("/firmware/auto-upgrade/status")
    assert response.status_code == 200
    data = response.json()
    assert data["enabled"] is False
    assert data["actions_enabled"] is False


def test_firmware_auto_upgrade_mode_persists(client, tmp_path):
    response = client.post("/firmware/auto-upgrade/mode", json={"enabled": True})
    assert response.status_code == 200
    assert response.json()["enabled"] is True
    state_path = tmp_path / "auto_upgrade.json"
    assert state_path.exists()
    assert json.loads(state_path.read_text(encoding="utf-8"))["enabled"] is True


def test_ap_ssh_access_status_endpoint(client):
    response = client.get("/controllers/default/inventory/aps/ssh-access/status")
    assert response.status_code == 200
    data = response.json()
    assert data["controller_id"] == "default"
    assert data["credentials_view_enabled"] is False
    assert data["username"] == "ubnt"
    assert data["password_hash_present"] is True


def test_ap_ssh_access_disabled_by_default(client):
    response = client.get("/controllers/default/inventory/aps/ssh-access")
    assert response.status_code == 403
    assert "CREDENTIALS_VIEW_ENABLED" in response.json()["detail"]


def test_ap_ssh_access_enabled(client, monkeypatch, tmp_path):
    monkeypatch.setenv("CREDENTIALS_VIEW_ENABLED", "true")
    monkeypatch.setenv("AP_SSH_STATE_PATH", str(tmp_path / "ap_ssh_state.json"))
    get_settings.cache_clear()

    response = client.get("/controllers/default/inventory/aps/ssh-access")
    assert response.status_code == 200
    data = response.json()
    assert data["credentials_view_enabled"] is True
    assert data["site_credentials"]["username"] == "ubnt"
    assert data["site_credentials"]["password"] == "mock-device-ssh-password"
    assert data["items"][0]["ip"] == "10.250.0.101"
