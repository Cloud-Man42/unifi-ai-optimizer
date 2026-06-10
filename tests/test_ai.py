"""Tests for the read-only AI explanation layer."""

from app.config import Settings, get_settings
from app.main import app, get_ai_client


class FakeAIClient:
    def explain_recommendation(self, recommendation):
        return f"AI explanation for {recommendation.affected_device}"


def test_ai_explain_disabled_by_default(client):
    analyze = client.get("/optimizer/analyze")
    rec_id = analyze.json()["recommendations"][0]["id"]

    response = client.post("/ai/explain", json={"recommendation_id": rec_id})

    assert response.status_code == 503
    assert "disabled" in response.json()["detail"].lower()


def test_ai_explain_requires_existing_recommendation(client):
    app.dependency_overrides[get_settings] = lambda: Settings(
        UNIFI_MOCK_MODE=True,
        AI_ENABLED=True,
    )
    app.dependency_overrides[get_ai_client] = lambda: FakeAIClient()

    response = client.post("/ai/explain", json={"recommendation_id": "missing"})

    assert response.status_code == 404


def test_ai_explain_returns_local_model_guidance(client):
    app.dependency_overrides[get_settings] = lambda: Settings(
        UNIFI_MOCK_MODE=True,
        AI_ENABLED=True,
        AI_PROVIDER="ollama",
        AI_MODEL="qwen2.5:0.5b-instruct",
    )
    app.dependency_overrides[get_ai_client] = lambda: FakeAIClient()
    analyze = client.get("/optimizer/analyze")
    rec = analyze.json()["recommendations"][0]

    response = client.post("/ai/explain", json={"recommendation_id": rec["id"]})

    assert response.status_code == 200
    data = response.json()
    assert data["provider"] == "ollama"
    assert data["model"] == "qwen2.5:0.5b-instruct"
    assert rec["affected_device"] in data["explanation"]
