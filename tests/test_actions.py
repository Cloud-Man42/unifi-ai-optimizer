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

    def upgrade_device_external(self, mac: str, firmware_url: str) -> dict:
        return {"result": "ok", "mac": mac, "url": firmware_url}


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


@pytest.fixture
def firmware_recommendation() -> Recommendation:
    return Recommendation(
        rule_id="stale_firmware",
        severity=Severity.MEDIUM,
        affected_device="AP-Warehouse",
        finding="Outdated firmware",
        reasoning="AP runs old firmware",
        recommended_action="Upgrade firmware",
        risk_level=RiskLevel.MEDIUM,
        confidence_score=0.85,
        rollback_hint="Manual downgrade via controller",
        evidence={
            "mac": "aa:bb:cc:11:22:03",
            "model": "U6-Mesh",
            "platform_code": "UAM6",
            "firmware": "6.5.55",
            "installed_firmware": "6.5.55",
            "latest_firmware": "7.0.80",
            "download_url": "https://fw-download.ubnt.com/data/unifi-firmware/mock-uam6.bin",
        },
    )


class FirmwareFakeUniFiClient(FakeUniFiClient):
    def get_device_config_by_mac(self, mac: str) -> dict:
        return {
            "_id": "device-fw-1",
            "mac": mac,
            "model": "U6-Mesh",
            "version": "6.5.55",
            "state": 1,
            "radio_table": [{"name": "wifi0", "radio": "ng", "ht": "20"}],
        }


def test_propose_firmware_upgrade_requires_download_url(firmware_recommendation):
    store = ActionStore()
    settings = Settings(UNIFI_MOCK_MODE=True, ACTIONS_REQUIRE_APPROVAL=True)
    incomplete = firmware_recommendation.model_copy(
        update={
            "evidence": {
                "mac": "aa:bb:cc:11:22:03",
                "model": "Mystery-AP",
                "firmware": "1.0.0",
            }
        }
    )

    with pytest.raises(HTTPException) as exc:
        store.propose(incomplete, {}, settings, action_type="upgrade_ap_firmware")

    assert exc.value.status_code == 400
    assert "download URL" in exc.value.detail


def test_propose_firmware_upgrade_enriches_catalog_fields_from_model(firmware_recommendation):
    store = ActionStore()
    settings = Settings(UNIFI_MOCK_MODE=True, ACTIONS_REQUIRE_APPROVAL=True)
    sparse = firmware_recommendation.model_copy(
        update={
            "evidence": {
                "mac": "aa:bb:cc:11:22:03",
                "model": "U6-Mesh",
                "firmware": "6.5.55",
            }
        }
    )

    proposal = store.propose(sparse, {}, settings, action_type="upgrade_ap_firmware")

    assert proposal.params["latest_firmware"] == "7.0.80"
    assert proposal.params["download_url"].startswith("https://")
    assert proposal.params["platform_code"] == "UAM6"


def test_execute_firmware_upgrade_creates_backup_and_triggers_upgrade(tmp_path, firmware_recommendation, monkeypatch):
    store = ActionStore()
    settings = Settings(
        UNIFI_MOCK_MODE=True,
        ACTIONS_ENABLED=True,
        ACTIONS_REQUIRE_APPROVAL=True,
        BACKUP_DIR=tmp_path / "backups",
        ACTION_AUDIT_PATH=tmp_path / "audit.json",
        FIRMWARE_CACHE_DIR=tmp_path / "firmware",
        FIRMWARE_UPGRADE_TIMEOUT_SECONDS=30,
        FIRMWARE_UPGRADE_POLL_SECONDS=5,
    )
    fake_client = FirmwareFakeUniFiClient()
    proposal = store.propose(firmware_recommendation, {}, settings, action_type="upgrade_ap_firmware")
    store.approve(proposal.id, "hm")

    upgraded: list[tuple[str, str]] = []

    def _capture_upgrade(mac: str, firmware_url: str) -> dict:
        upgraded.append((mac, firmware_url))
        return {"result": "ok"}

    monkeypatch.setattr(fake_client, "upgrade_device_external", _capture_upgrade)
    monkeypatch.setattr(
        store,
        "_poll_firmware_upgrade",
        lambda *_args, **_kwargs: {
            "status": "completed",
            "firmware": "7.0.80",
            "target_firmware": "7.0.80",
        },
    )

    response = store.execute(proposal.id, settings, client=fake_client)

    assert response.status == "executed"
    assert upgraded == [("aa:bb:cc:11:22:03", firmware_recommendation.evidence["download_url"])]
    assert (settings.firmware_cache_dir / "UAM6-7.0.80.bin").exists()


def test_rollback_firmware_upgrade_is_not_supported(tmp_path, firmware_recommendation, monkeypatch):
    store = ActionStore()
    settings = Settings(
        UNIFI_MOCK_MODE=True,
        ACTIONS_ENABLED=True,
        ACTIONS_REQUIRE_APPROVAL=True,
        BACKUP_DIR=tmp_path / "backups",
        ACTION_AUDIT_PATH=tmp_path / "audit.json",
        FIRMWARE_CACHE_DIR=tmp_path / "firmware",
        FIRMWARE_UPGRADE_TIMEOUT_SECONDS=30,
        FIRMWARE_UPGRADE_POLL_SECONDS=5,
    )
    fake_client = FirmwareFakeUniFiClient()
    proposal = store.propose(firmware_recommendation, {}, settings, action_type="upgrade_ap_firmware")
    store.approve(proposal.id, "hm")
    monkeypatch.setattr(
        store,
        "_poll_firmware_upgrade",
        lambda *_args, **_kwargs: {
            "status": "completed",
            "firmware": "7.0.80",
            "target_firmware": "7.0.80",
        },
    )
    store.execute(proposal.id, settings, client=fake_client)

    with pytest.raises(HTTPException) as exc:
        store.rollback(proposal.id, settings, fake_client, approved_by="hm")

    assert exc.value.status_code == 400
    assert "not supported" in exc.value.detail.lower()


def test_execute_firmware_upgrade_rejects_already_current_firmware(tmp_path, firmware_recommendation):
    store = ActionStore()
    settings = Settings(
        UNIFI_MOCK_MODE=True,
        ACTIONS_ENABLED=True,
        ACTIONS_REQUIRE_APPROVAL=True,
        BACKUP_DIR=tmp_path / "backups",
        ACTION_AUDIT_PATH=tmp_path / "audit.json",
        FIRMWARE_CACHE_DIR=tmp_path / "firmware",
    )
    fake_client = FirmwareFakeUniFiClient()

    def _current_firmware(_mac: str) -> dict:
        return {
            "_id": "device-fw-1",
            "mac": "aa:bb:cc:11:22:03",
            "version": "7.0.80",
            "state": 1,
        }

    fake_client.get_device_config_by_mac = _current_firmware  # type: ignore[method-assign]
    proposal = store.propose(firmware_recommendation, {}, settings, action_type="upgrade_ap_firmware")
    store.approve(proposal.id, "hm")

    with pytest.raises(HTTPException) as exc:
        store.execute(proposal.id, settings, client=fake_client)

    assert exc.value.status_code == 400
    assert "already runs firmware" in exc.value.detail.lower()


def test_upgrade_ap_firmware_direct_auto_approves_and_executes(tmp_path, monkeypatch):
    from app.firmware_upgrade import evaluate_ap_firmware
    from app.mock_data import MOCK_ACCESS_POINTS

    store = ActionStore()
    settings = Settings(
        UNIFI_MOCK_MODE=True,
        ACTIONS_ENABLED=True,
        ACTIONS_REQUIRE_APPROVAL=True,
        BACKUP_DIR=tmp_path / "backups",
        ACTION_AUDIT_PATH=tmp_path / "audit.json",
        FIRMWARE_CACHE_DIR=tmp_path / "firmware",
        FIRMWARE_UPGRADE_TIMEOUT_SECONDS=30,
        FIRMWARE_UPGRADE_POLL_SECONDS=5,
    )
    fake_client = FirmwareFakeUniFiClient()
    ap = next(item for item in MOCK_ACCESS_POINTS if item.name == "AP-Warehouse")
    item = evaluate_ap_firmware(ap, settings)
    monkeypatch.setattr(
        store,
        "_poll_firmware_upgrade",
        lambda *_args, **_kwargs: {
            "status": "completed",
            "firmware": "7.0.80",
            "target_firmware": "7.0.80",
        },
    )

    response = store.upgrade_ap_firmware_direct(
        controller_id="default",
        item=item,
        settings=settings,
        client=fake_client,
        approved_by="web-ui",
    )

    assert response.status == "executed"
    assert response.proposal_id is not None
    assert store.get_proposal(response.proposal_id).status == "executed"
