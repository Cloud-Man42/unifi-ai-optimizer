"""Negative API tests for validation, dependency failures, and safety gates."""

from app.main import app, get_optimizer, get_unifi_client
from app.models import AnalysisResult, OptimizerReport
from app.unifi_client import UniFiError


class FailingUniFiClient:
    source = "live"
    is_connected = False

    def check_reachable(self) -> bool:
        return False

    def get_access_points(self):
        raise UniFiError("controller unavailable")

    def get_clients(self):
        raise UniFiError("controller unavailable")


class FailingOptimizer:
    def analyze(self) -> AnalysisResult:
        raise UniFiError("optimizer inventory fetch failed")

    def build_report(self) -> OptimizerReport:
        raise UniFiError("optimizer report failed")


def test_inventory_aps_returns_502_when_unifi_adapter_fails(client):
    app.dependency_overrides[get_unifi_client] = lambda: FailingUniFiClient()

    response = client.get("/inventory/aps")

    assert response.status_code == 502
    assert response.json()["detail"] == "controller unavailable"


def test_inventory_clients_returns_502_when_unifi_adapter_fails(client):
    app.dependency_overrides[get_unifi_client] = lambda: FailingUniFiClient()

    response = client.get("/inventory/clients")

    assert response.status_code == 502
    assert response.json()["detail"] == "controller unavailable"


def test_optimizer_analyze_returns_502_when_optimizer_fails(client):
    app.dependency_overrides[get_optimizer] = lambda: FailingOptimizer()

    response = client.get("/optimizer/analyze")

    assert response.status_code == 502
    assert response.json()["detail"] == "optimizer inventory fetch failed"


def test_optimizer_report_returns_502_when_optimizer_fails(client):
    app.dependency_overrides[get_optimizer] = lambda: FailingOptimizer()

    response = client.get("/optimizer/report")

    assert response.status_code == 502
    assert response.json()["detail"] == "optimizer report failed"


def test_propose_requires_recommendation_id(client):
    response = client.post("/actions/propose", json={})

    assert response.status_code == 422


def test_propose_unknown_recommendation_returns_404(client):
    response = client.post("/actions/propose", json={"recommendation_id": "missing"})

    assert response.status_code == 404
    assert "Run GET /optimizer/analyze first" in response.json()["detail"]


def test_execute_requires_proposal_id(client):
    response = client.post("/actions/execute", json={})

    assert response.status_code == 422


def test_unknown_route_returns_404(client):
    response = client.get("/does-not-exist")

    assert response.status_code == 404


def test_openapi_contract_exposes_expected_paths(client):
    response = client.get("/openapi.json")

    assert response.status_code == 200
    paths = response.json()["paths"]
    assert "/health" in paths
    assert "/optimizer/analyze" in paths
    assert "/actions/execute" in paths
