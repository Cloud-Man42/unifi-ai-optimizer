"""Action proposal store and execute gate (write operations disabled by default)."""

from __future__ import annotations

import logging
import json
from typing import Any
from datetime import datetime
from uuid import uuid4

from fastapi import HTTPException, status

from app.config import Settings
from app.models import (
    ActionExecuteResponse,
    ActionProposal,
    ActionProposalStatus,
    Recommendation,
)
from app.unifi_client import UniFiClientProtocol, UniFiError

logger = logging.getLogger(__name__)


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
        if action_type not in {"set_2g_channel_width_20"}:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Unsupported action_type '{action_type}'",
            )
        merged_params = {**recommendation.evidence, **params}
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
            result = self._execute_whitelisted_action(proposal, client, backup["snapshot"])
        except UniFiError as exc:
            proposal.status = ActionProposalStatus.FAILED
            self._audit(settings, "execute_failed", proposal, {"error": str(exc)})
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

        proposal.status = ActionProposalStatus.EXECUTED
        proposal.executed_at = datetime.now()
        self._audit(settings, "execute", proposal, {"result": result})
        return ActionExecuteResponse(
            status="executed",
            message="Action executed. Backup is available for rollback.",
            proposal_id=proposal_id,
            backup_id=proposal.backup_id,
        )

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
        backup = {
            "id": backup_id,
            "proposal_id": proposal.id,
            "controller_id": proposal.controller_id,
            "action_type": proposal.action_type,
            "created_at": datetime.now().isoformat(),
            "snapshot": snapshot,
        }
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
        snapshot: dict[str, Any],
    ) -> dict[str, Any]:
        if proposal.action_type != "set_2g_channel_width_20":
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unsupported action")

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
