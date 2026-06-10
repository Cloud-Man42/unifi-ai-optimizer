"""Tests for FastAPI endpoints."""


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
