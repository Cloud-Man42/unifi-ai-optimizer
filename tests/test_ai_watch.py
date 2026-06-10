"""Tests for continuous AI WiFi quality watch."""

import json
import os
from datetime import datetime
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.ai_watch import (
    AIWatchStore,
    ai_watch_service,
    build_eval_context,
    parse_ai_watch_assessment,
)
from app.config import get_settings
from app.main import app, get_ai_client
from app.models import AIWatchOverallStatus, ControllerMonitorSnapshot, ControllerPublic
from app.monitoring import monitoring_service


class FakeAIWatchClient:
    def explain_recommendation(self, recommendation):
        return f"AI explanation for {recommendation.affected_device}"

    def evaluate_wifi_quality(self, context, settings):
        return json.dumps(
            {
                "quality_score": 78,
                "overall_status": "degraded",
                "summary": "Channel utilization is moderate with one offline AP.",
                "concerns": [
                    {
                        "severity": "high",
                        "title": "Offline access point",
                        "detail": "One AP is offline and may create a coverage gap.",
                    }
                ],
                "suggestions": ["Check PoE and uplink for the offline AP."],
            }
        )


@pytest.fixture
def ai_watch_client(tmp_path) -> TestClient:
    os.environ["MONITORING_ENABLED"] = "true"
    os.environ["AI_ENABLED"] = "true"
    os.environ["AI_WATCH_ENABLED"] = "true"
    os.environ["AI_WATCH_INTERVAL_SECONDS"] = "300"
    os.environ["AI_WATCH_HISTORY_PATH"] = str(tmp_path / "ai_watch_history.json")
    os.environ["MONITORING_HISTORY_PATH"] = str(tmp_path / "monitoring_history.json")
    get_settings.cache_clear()
    monitoring_service._store._controllers.clear()
    monitoring_service._store._last_poll_at = None
    monitoring_service._store.configure(get_settings())
    ai_watch_service._store._controllers.clear()
    ai_watch_service._store._last_eval_at = None
    ai_watch_service._store.configure(get_settings())
    fake_client = FakeAIWatchClient()
    app.dependency_overrides[get_ai_client] = lambda: fake_client
    with patch("app.ai_watch.create_ai_client", return_value=fake_client):
        with TestClient(app) as client:
            yield client
    awaitable_stop = ai_watch_service._task
    if awaitable_stop is not None:
        ai_watch_service._running = False
        awaitable_stop.cancel()
    app.dependency_overrides.clear()
    os.environ["AI_WATCH_ENABLED"] = "false"
    os.environ["AI_ENABLED"] = "false"
    os.environ["MONITORING_ENABLED"] = "false"
    get_settings.cache_clear()


def test_parse_ai_watch_assessment_from_json():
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
    settings = get_settings()
    raw = json.dumps(
        {
            "quality_score": 92,
            "overall_status": "good",
            "summary": "WiFi quality looks healthy.",
            "concerns": [],
            "suggestions": ["Continue monitoring peak utilization."],
        }
    )
    assessment = parse_ai_watch_assessment(controller, settings, {}, raw)

    assert assessment.quality_score == 92
    assert assessment.overall_status == AIWatchOverallStatus.GOOD
    assert assessment.summary == "WiFi quality looks healthy."


def test_build_eval_context_includes_trend_and_findings():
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
    snapshot = ControllerMonitorSnapshot(
        controller_id="default",
        controller_name="Default UniFi Controller",
        collected_at=datetime.now(),
        total_clients=5,
        connected_aps=2,
        offline_aps=1,
        total_aps=3,
        avg_channel_util_pct=20.0,
        max_channel_util_pct=35.0,
        access_points=[],
    )
    settings = get_settings()
    context = build_eval_context(controller, settings, [snapshot], None)

    assert context["latest_monitoring"]["total_clients"] == 5
    assert len(context["monitoring_trend"]) == 1


def test_ai_watch_status_disabled_by_default(client: TestClient):
    response = client.get("/ai/watch/status")
    assert response.status_code == 200
    payload = response.json()
    assert payload["enabled"] is False
    assert payload["active"] is False


def test_ai_watch_evaluate_disabled_returns_503(client: TestClient):
    response = client.post("/ai/watch/evaluate")
    assert response.status_code == 503


def test_ai_watch_evaluate_records_assessment(ai_watch_client: TestClient):
    ai_watch_client.post("/monitoring/poll")
    response = ai_watch_client.post("/ai/watch/evaluate")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"]["active"] is True
    assert len(payload["assessments"]) >= 1
    assert payload["assessments"][0]["quality_score"] == 78


def test_ai_watch_controller_history_endpoint(ai_watch_client: TestClient):
    ai_watch_client.post("/monitoring/poll")
    ai_watch_client.post("/ai/watch/evaluate")
    response = ai_watch_client.get("/ai/watch/controllers/default?limit=5")
    assert response.status_code == 200
    payload = response.json()
    assert payload["latest"] is not None
    assert payload["latest"]["overall_status"] == "degraded"
    assert len(payload["history"]) >= 1


def test_ai_watch_store_persists_history(tmp_path):
    store = AIWatchStore()
    os.environ["AI_WATCH_HISTORY_PATH"] = str(tmp_path / "ai_watch_history.json")
    get_settings.cache_clear()
    store.configure(get_settings())
    assessment = parse_ai_watch_assessment(
        ControllerPublic(
            id="default",
            name="Default UniFi Controller",
            base_url="https://controller:8443",
            site="default",
            verify_ssl=False,
            mock_mode=True,
            enabled=True,
            created_at=datetime.now(),
            updated_at=datetime.now(),
        ),
        get_settings(),
        {},
        json.dumps(
            {
                "quality_score": 80,
                "overall_status": "good",
                "summary": "Stable",
                "concerns": [],
                "suggestions": [],
            }
        ),
    )
    store.record_assessment(assessment)
    store.finish_eval()

    reloaded = AIWatchStore()
    reloaded.configure(get_settings())
    assert reloaded.latest("default") is not None
    assert reloaded.latest("default").quality_score == 80
