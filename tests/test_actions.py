"""Unit tests for action proposal and execution safety behavior."""

import pytest
from fastapi import HTTPException

from app.actions import ActionStore
from app.config import Settings
from app.models import Recommendation, RiskLevel, Severity


class FakeUniFiClient:
    source = "mock"
    is_connected = True

    def __init__(self) -> None:
        self.updated: list[tuple[str, dict]] = []

    def get_device_config_by_mac(self, mac: str) -> dict:
        return {
            "_id": "device-1",
            "mac": mac,
            "radio_table": [
                {"name": "wifi0", "radio": "ng", "ht": "40"},
                {"name": "wifi1", "radio": "na", "ht": "80"},
            ],
        }

    def update_device_config(self, device_id: str, payload: dict) -> dict:
        self.updated.append((device_id, payload))
        return {"ok": True, "device_id": device_id, "payload": payload}


@pytest.fixture
def recommendation() -> Recommendation:
    return Recommendation(
        rule_id="ap_offline",
        severity=Severity.CRITICAL,
        affected_device="AP-Lobby",
        finding="AP is offline",
        reasoning="Controller reports offline state",
        recommended_action="Check PoE and cabling",
        risk_level=RiskLevel.LOW,
        confidence_score=0.98,
        rollback_hint="No config rollback needed",
        evidence={"mac": "aa:bb:cc:11:22:01"},
    )


def test_propose_caches_pending_action(recommendation):
    store = ActionStore()
    settings = Settings(ACTIONS_REQUIRE_APPROVAL=True)

    proposal = store.propose(recommendation, {"ticket": "INC-1"}, settings)

    assert proposal.status == "pending_approval"
    assert proposal.approval_required is True
    assert proposal.params == {"mac": "aa:bb:cc:11:22:01", "ticket": "INC-1"}
    assert store.get_proposal(proposal.id) == proposal


def test_execute_missing_proposal_raises_404():
    store = ActionStore()

    with pytest.raises(HTTPException) as exc:
        store.execute("missing", Settings())

    assert exc.value.status_code == 404


def test_execute_disabled_raises_403(recommendation):
    store = ActionStore()
    settings = Settings(ACTIONS_ENABLED=False)
    proposal = store.propose(recommendation, {}, settings)

    with pytest.raises(HTTPException) as exc:
        store.execute(proposal.id, settings)

    assert exc.value.status_code == 403
    assert "disabled" in exc.value.detail.lower()


def test_execute_requires_approval_when_enabled(recommendation):
    store = ActionStore()
    settings = Settings(ACTIONS_ENABLED=True, ACTIONS_REQUIRE_APPROVAL=True)
    proposal = store.propose(recommendation, {}, settings)

    with pytest.raises(HTTPException) as exc:
        store.execute(proposal.id, settings)

    assert exc.value.status_code == 403
    assert "approval required" in exc.value.detail.lower()


def test_execute_enabled_with_approval_creates_backup_and_updates_2g_radio(tmp_path, recommendation):
    store = ActionStore()
    settings = Settings(
        ACTIONS_ENABLED=True,
        ACTIONS_REQUIRE_APPROVAL=True,
        BACKUP_DIR=tmp_path / "backups",
        ACTION_AUDIT_PATH=tmp_path / "audit.json",
    )
    proposal = store.propose(recommendation, {}, settings)
    store.approve(proposal.id, "hm")
    fake_client = FakeUniFiClient()

    response = store.execute(proposal.id, settings, client=fake_client)

    assert response.status == "executed"
    assert response.proposal_id == proposal.id
    assert response.backup_id is not None
    assert store.get_proposal(proposal.id).status == "executed"
    assert fake_client.updated[0][0] == "device-1"
    assert fake_client.updated[0][1]["radio_table"][0]["ht"] == "20"
    assert fake_client.updated[0][1]["radio_table"][1]["ht"] == "80"
    assert (settings.backup_dir / f"{response.backup_id}.json").exists()


def test_rollback_restores_radio_table_from_backup(tmp_path, recommendation):
    store = ActionStore()
    settings = Settings(
        ACTIONS_ENABLED=True,
        ACTIONS_REQUIRE_APPROVAL=True,
        BACKUP_DIR=tmp_path / "backups",
        ACTION_AUDIT_PATH=tmp_path / "audit.json",
    )
    fake_client = FakeUniFiClient()
    proposal = store.propose(recommendation, {}, settings)
    store.approve(proposal.id, "hm")
    store.execute(proposal.id, settings, client=fake_client)

    response = store.rollback(proposal.id, settings, fake_client, approved_by="hm")

    assert response.status == "rolled_back"
    assert store.get_proposal(proposal.id).status == "rolled_back"
    assert fake_client.updated[-1][1]["radio_table"][0]["ht"] == "40"
