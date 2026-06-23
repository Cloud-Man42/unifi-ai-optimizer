"""Action proposal store and execute gate (write operations disabled by default)."""

from __future__ import annotations

import logging
import json
import time
from typing import Any
from datetime import datetime
from uuid import uuid4

from fastapi import HTTPException, status

from app.config import Settings
from app.firmware_catalog import FirmwareCatalogError, get_firmware_catalog, resolve_platform_code
from app.models import (
    ActionExecuteResponse,
    ActionProposal,
    ActionProposalStatus,
    DeviceState,
    Recommendation,
    RiskLevel,
    Severity,
)
from app.firmware_utils import compare_firmware
from app.unifi_client import UniFiClientProtocol, UniFiError

logger = logging.getLogger(__name__)

SUPPORTED_ACTION_TYPES = {"set_2g_channel_width_20", "upgrade_ap_firmware"}


class ActionStore:
    """In-memory store for action proposals and recommendation cache."""

    def __init__(self) -> None:
        self._proposals: dict[str, ActionProposal] = {}
        self._recommendations: dict[str, Recommendation] = {}

    def cache_recommendations(self, recommendations: list[Recommendation]) -> None:
        for rec in recommendations:
            self._recommendations[rec.id] = rec

    def get_recommendation(self, recommendation_id: str) -> Recommendation | None:
        return self._recommendations.get(recommendation_id)

    def get_proposal(self, proposal_id: str) -> ActionProposal | None:
        return self._proposals.get(proposal_id)

    def list_proposals(self) -> list[ActionProposal]:
        return list(self._proposals.values())

    def propose(
        self,
        recommendation: Recommendation,
        params: dict[str, Any],
        settings: Settings,
        controller_id: str = "default",
        action_type: str = "set_2g_channel_width_20",
    ) -> ActionProposal:
        if action_type not in SUPPORTED_ACTION_TYPES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Unsupported action_type '{action_type}'",
            )
        merged_params = {**recommendation.evidence, **params}
        if action_type == "upgrade_ap_firmware":
            merged_params = self._enrich_firmware_params(merged_params, settings)
            self._validate_firmware_proposal(merged_params)
        proposal = ActionProposal(
            recommendation_id=recommendation.id,
            controller_id=controller_id,
            action_type=action_type,
            proposed_action=recommendation.recommended_action,
            affected_device=recommendation.affected_device,
            params=merged_params,
            approval_required=settings.actions_require_approval,
        )
        self._proposals[proposal.id] = proposal
        logger.info(
            "Action proposed",
            extra={
                "extra_fields": {
                    "proposal_id": proposal.id,
                    "recommendation_id": recommendation.id,
                    "rule_id": recommendation.rule_id,
                    "action_type": action_type,
                }
            },
        )
        return proposal

    def approve(self, proposal_id: str, approved_by: str) -> ActionProposal:
        proposal = self._get_proposal_or_404(proposal_id)
        proposal.status = ActionProposalStatus.APPROVED
        proposal.approved_by = approved_by
        proposal.approved_at = datetime.now()
        return proposal

    def execute(
        self,
        proposal_id: str,
        settings: Settings,
        client: UniFiClientProtocol | None = None,
        approved_by: str | None = None,
    ) -> ActionExecuteResponse:
        proposal = self._get_proposal_or_404(proposal_id)

        if not settings.actions_enabled:
            logger.warning(
                "Action execution blocked — write actions disabled",
                extra={"extra_fields": {"proposal_id": proposal_id}},
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    "Write actions are disabled. Set ACTIONS_ENABLED=true only after "
                    "approval workflow, backup, and rollback mechanisms are in place."
                ),
            )

        if approved_by and proposal.status == ActionProposalStatus.PENDING_APPROVAL:
            self.approve(proposal_id, approved_by)

        if settings.actions_require_approval and proposal.status != ActionProposalStatus.APPROVED:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Approval required before executing this action.",
            )

        if client is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="A UniFi client is required to execute live actions",
            )

        backup = self._create_backup(proposal, settings, client)
        try:
            result = self._execute_whitelisted_action(proposal, client, backup, settings)
        except (UniFiError, FirmwareCatalogError) as exc:
            proposal.status = ActionProposalStatus.FAILED
            self._audit(settings, "execute_failed", proposal, {"error": str(exc)})
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
        except HTTPException:
            proposal.status = ActionProposalStatus.FAILED
            raise

        proposal.status = ActionProposalStatus.EXECUTED
        proposal.executed_at = datetime.now()
        self._audit(settings, "execute", proposal, {"result": result})
        message = (
            "Firmware upgrade triggered. AP will reboot during the upgrade."
            if proposal.action_type == "upgrade_ap_firmware"
            else "Action executed. Backup is available for rollback."
        )
        return ActionExecuteResponse(
            status="executed",
            message=message,
            proposal_id=proposal_id,
            backup_id=proposal.backup_id,
        )

    def upgrade_ap_firmware_direct(
        self,
        controller_id: str,
        item: Any,
        settings: Settings,
        client: UniFiClientProtocol,
        approved_by: str,
    ) -> ActionExecuteResponse:
        from app.firmware_upgrade import build_upgrade_params

        params = build_upgrade_params(item)
        recommendation = Recommendation(
            id=str(uuid4()),
            rule_id="stale_firmware",
            severity=Severity.MEDIUM,
            affected_device=item.name,
            finding=f"Outdated firmware ({item.installed_firmware}) on {item.name}",
            reasoning=(
                f"Upgrade {item.name} ({item.model}) from {item.installed_firmware} "
                f"to {item.latest_firmware}."
            ),
            recommended_action=(
                f"Upgrade {item.name} ({item.model}) from {item.installed_firmware} "
                f"to {item.latest_firmware} during a maintenance window."
            ),
            risk_level=RiskLevel.MEDIUM,
            confidence_score=0.9,
            rollback_hint="Firmware downgrade must be performed manually via the UniFi controller.",
            evidence=params,
        )
        proposal = self.propose(
            recommendation,
            {},
            settings,
            controller_id=controller_id,
            action_type="upgrade_ap_firmware",
        )
        return self.execute(proposal.id, settings, client, approved_by=approved_by)

    def rollback(
        self,
        proposal_id: str,
        settings: Settings,
        client: UniFiClientProtocol,
        approved_by: str,
    ) -> ActionExecuteResponse:
        proposal = self._get_proposal_or_404(proposal_id)
        if not settings.actions_enabled:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Write actions are disabled")
        if proposal.status != ActionProposalStatus.EXECUTED or not proposal.backup_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Only executed proposals with a backup can be rolled back",
            )
        if proposal.action_type == "upgrade_ap_firmware":
            self._audit(
                settings,
                "rollback_manual_required",
                proposal,
                {
                    "approved_by": approved_by,
                    "message": "Firmware rollback must be performed manually via UniFi controller.",
                },
            )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    "Automatic firmware rollback is not supported. Restore the previous firmware "
                    "manually via the UniFi controller using the version recorded in the backup."
                ),
            )
        backup = self._read_backup(settings, proposal.backup_id)
        snapshot = backup["snapshot"]
        device_id = snapshot.get("_id")
        radio_table = snapshot.get("radio_table")
        if not device_id or not radio_table:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Backup is missing device config")
        result = client.update_device_config(device_id, {"radio_table": radio_table})
        proposal.status = ActionProposalStatus.ROLLED_BACK
        proposal.rollback_at = datetime.now()
        self._audit(settings, "rollback", proposal, {"approved_by": approved_by, "result": result})
        return ActionExecuteResponse(
            status="rolled_back",
            message="Rollback applied from backup.",
            proposal_id=proposal_id,
            backup_id=proposal.backup_id,
        )

    def _enrich_firmware_params(self, params: dict[str, Any], settings: Settings) -> dict[str, Any]:
        enriched = dict(params)
        platform_code = enriched.get("platform_code")
        model = enriched.get("model")
        if not platform_code and model:
            platform_code = resolve_platform_code(str(model))
            if platform_code:
                enriched["platform_code"] = platform_code

        installed = enriched.get("installed_firmware") or enriched.get("firmware")
        if installed and not enriched.get("installed_firmware"):
            enriched["installed_firmware"] = installed

        if not platform_code:
            return enriched

        catalog = get_firmware_catalog(settings)
        try:
            release = catalog.get_latest(str(platform_code))
            if not enriched.get("latest_firmware"):
                enriched["latest_firmware"] = release.version
            if not enriched.get("download_url"):
                enriched["download_url"] = release.download_url
        except FirmwareCatalogError:
            if installed and not enriched.get("latest_firmware"):
                is_stale, target = catalog.is_stale(str(installed), str(platform_code))
                if is_stale:
                    enriched["latest_firmware"] = target
        return enriched

    def _validate_firmware_proposal(self, params: dict[str, Any]) -> None:
        required = ("mac", "latest_firmware", "download_url")
        missing = [key for key in required if not params.get(key)]
        if missing:
            if "download_url" in missing:
                detail = (
                    "Firmware upgrade cannot be automated because no download URL is available. "
                    "Use the firmware inventory panel to upgrade eligible access points, or upgrade "
                    "manually via the UniFi controller."
                )
            else:
                detail = f"Firmware upgrade proposal is missing required fields: {', '.join(missing)}"
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=detail,
            )

    def _get_proposal_or_404(self, proposal_id: str) -> ActionProposal:
        proposal = self._proposals.get(proposal_id)
        if proposal is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Proposal '{proposal_id}' not found",
            )
        return proposal

    def _target_mac(self, proposal: ActionProposal) -> str:
        target_mac = proposal.params.get("mac") or proposal.params.get("ap_mac") or proposal.params.get("target_mac")
        if not target_mac:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Action proposal is missing target AP MAC address",
            )
        return str(target_mac)

    def _create_backup(
        self,
        proposal: ActionProposal,
        settings: Settings,
        client: UniFiClientProtocol,
    ) -> dict[str, Any]:
        snapshot = client.get_device_config_by_mac(self._target_mac(proposal))
        backup_id = str(uuid4())
        backup: dict[str, Any] = {
            "id": backup_id,
            "proposal_id": proposal.id,
            "controller_id": proposal.controller_id,
            "action_type": proposal.action_type,
            "created_at": datetime.now().isoformat(),
            "snapshot": snapshot,
        }
        if proposal.action_type == "upgrade_ap_firmware":
            backup["firmware_before"] = snapshot.get("version") or snapshot.get("fw_version")
            backup["target_firmware"] = proposal.params.get("latest_firmware")
            backup["download_url"] = proposal.params.get("download_url")
        settings.backup_dir.mkdir(parents=True, exist_ok=True)
        (settings.backup_dir / f"{backup_id}.json").write_text(
            json.dumps(backup, indent=2, default=str),
            encoding="utf-8",
        )
        proposal.backup_id = backup_id
        proposal.status = ActionProposalStatus.BACKED_UP
        self._audit(settings, "backup", proposal, {"backup_id": backup_id})
        return backup

    def _read_backup(self, settings: Settings, backup_id: str) -> dict[str, Any]:
        path = settings.backup_dir / f"{backup_id}.json"
        if not path.exists():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Backup not found")
        return json.loads(path.read_text(encoding="utf-8"))

    def _execute_whitelisted_action(
        self,
        proposal: ActionProposal,
        client: UniFiClientProtocol,
        backup: dict[str, Any],
        settings: Settings,
    ) -> dict[str, Any]:
        if proposal.action_type == "set_2g_channel_width_20":
            return self._execute_set_2g_channel_width(proposal, client, backup["snapshot"])
        if proposal.action_type == "upgrade_ap_firmware":
            return self._execute_firmware_upgrade(proposal, client, backup, settings)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unsupported action")

    def _execute_set_2g_channel_width(
        self,
        proposal: ActionProposal,
        client: UniFiClientProtocol,
        snapshot: dict[str, Any],
    ) -> dict[str, Any]:
        device_id = snapshot.get("_id")
        radio_table = snapshot.get("radio_table") or []
        if not device_id or not isinstance(radio_table, list):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Device config is missing radio_table")

        updated_radio_table = []
        changed = False
        for radio in radio_table:
            if not isinstance(radio, dict):
                updated_radio_table.append(radio)
                continue
            updated_radio = dict(radio)
            radio_name = str(updated_radio.get("radio") or updated_radio.get("band") or "").lower()
            if radio_name in {"ng", "2.4ghz", "2g"} or str(updated_radio.get("band", "")).startswith("2.4"):
                updated_radio["ht"] = "20"
                changed = True
            updated_radio_table.append(updated_radio)

        if not changed:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No 2.4 GHz radio found to update")
        return client.update_device_config(device_id, {"radio_table": updated_radio_table})

    def _execute_firmware_upgrade(
        self,
        proposal: ActionProposal,
        client: UniFiClientProtocol,
        backup: dict[str, Any],
        settings: Settings,
    ) -> dict[str, Any]:
        snapshot = backup["snapshot"]
        mac = self._target_mac(proposal)
        installed = str(snapshot.get("version") or snapshot.get("fw_version") or proposal.params.get("firmware", ""))
        target_firmware = str(proposal.params["latest_firmware"])
        download_url = str(proposal.params["download_url"])
        platform_code = str(proposal.params.get("platform_code") or "unknown")

        state = snapshot.get("state")
        if state not in {1, "1", "connected", DeviceState.CONNECTED.value}:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Firmware upgrade requires the AP to be connected",
            )

        if compare_firmware(installed, target_firmware) >= 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"AP already runs firmware {installed}, which is not below target {target_firmware}",
            )

        catalog = get_firmware_catalog(settings)
        cache_meta = catalog.download_firmware(download_url, platform_code, target_firmware)
        upgrade_result = client.upgrade_device_external(mac, download_url)
        poll_result = self._poll_firmware_upgrade(client, mac, target_firmware, settings)

        return {
            "upgrade_result": upgrade_result,
            "cache_meta": cache_meta,
            "poll_result": poll_result,
            "firmware_before": installed,
            "target_firmware": target_firmware,
        }

    def _poll_firmware_upgrade(
        self,
        client: UniFiClientProtocol,
        mac: str,
        target_firmware: str,
        settings: Settings,
    ) -> dict[str, Any]:
        deadline = time.monotonic() + settings.firmware_upgrade_timeout_seconds
        last_version: str | None = None
        while time.monotonic() < deadline:
            snapshot = client.get_device_config_by_mac(mac)
            last_version = str(snapshot.get("version") or snapshot.get("fw_version") or "unknown")
            if compare_firmware(last_version, target_firmware) >= 0:
                return {
                    "status": "completed",
                    "firmware": last_version,
                    "target_firmware": target_firmware,
                }
            time.sleep(settings.firmware_upgrade_poll_seconds)

        return {
            "status": "timeout",
            "firmware": last_version,
            "target_firmware": target_firmware,
            "message": "Upgrade triggered but target firmware was not confirmed before timeout",
        }

    def _audit(self, settings: Settings, event: str, proposal: ActionProposal, details: dict[str, Any]) -> None:
        settings.action_audit_path.parent.mkdir(parents=True, exist_ok=True)
        rows: list[dict[str, Any]] = []
        if settings.action_audit_path.exists():
            try:
                rows = json.loads(settings.action_audit_path.read_text(encoding="utf-8")).get("events", [])
            except json.JSONDecodeError:
                rows = []
        rows.append(
            {
                "timestamp": datetime.now().isoformat(),
                "event": event,
                "proposal_id": proposal.id,
                "controller_id": proposal.controller_id,
                "action_type": proposal.action_type,
                "status": proposal.status.value,
                "details": details,
            }
        )
        settings.action_audit_path.write_text(json.dumps({"events": rows}, indent=2), encoding="utf-8")


action_store = ActionStore()
