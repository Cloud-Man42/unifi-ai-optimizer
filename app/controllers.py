"""Server-local UniFi controller registry.

The MVP stores controller credentials in a local JSON file that is excluded from git.
For production hardening, replace this with an encrypted secret store.
"""

from __future__ import annotations

import json
import os
from datetime import datetime
from uuid import uuid4

from fastapi import HTTPException, status

from app.config import Settings
from app.models import ControllerCreateRequest, ControllerPublic, ControllerUpdateRequest, StoredController


DEFAULT_CONTROLLER_ID = "default"


class ControllerStore:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._path = settings.controller_store_path

    def list_controllers(self) -> list[ControllerPublic]:
        controllers = [self.default_controller()]
        controllers.extend(c.to_public() for c in self._load())
        return controllers

    def default_controller(self) -> ControllerPublic:
        now = datetime.now()
        return ControllerPublic(
            id=DEFAULT_CONTROLLER_ID,
            name="Default UniFi Controller",
            base_url=self._settings.unifi_base_url,
            site=self._settings.unifi_site,
            verify_ssl=self._settings.unifi_verify_ssl,
            mock_mode=self._settings.unifi_mock_mode,
            enabled=True,
            created_at=now,
            updated_at=now,
        )

    def add_controller(self, request: ControllerCreateRequest) -> ControllerPublic:
        controllers = self._load()
        if any(c.name.lower() == request.name.lower() for c in controllers):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Controller named '{request.name}' already exists",
            )

        now = datetime.now()
        controller = StoredController(
            id=str(uuid4()),
            name=request.name,
            base_url=request.base_url.rstrip("/"),
            site=request.site,
            verify_ssl=request.verify_ssl,
            mock_mode=request.mock_mode,
            enabled=request.enabled,
            username=request.username if request.username is not None else current.username,
            password=request.password,
            created_at=now,
            updated_at=now,
        )
        controllers.append(controller)
        self._save(controllers)
        return controller.to_public()

    def update_controller(self, controller_id: str, request: ControllerUpdateRequest) -> ControllerPublic:
        if controller_id == DEFAULT_CONTROLLER_ID:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Default controller is configured through environment variables and cannot be modified here",
            )

        controllers = self._load()
        index = self._find_index(controllers, controller_id)
        if any(
            c.id != controller_id and c.name.lower() == request.name.lower()
            for c in controllers
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Controller named '{request.name}' already exists",
            )

        current = controllers[index]
        updated = StoredController(
            id=current.id,
            name=request.name,
            base_url=request.base_url.rstrip("/"),
            site=request.site,
            verify_ssl=request.verify_ssl,
            mock_mode=request.mock_mode,
            enabled=request.enabled,
            username=request.username,
            password=request.password if request.password is not None else current.password,
            created_at=current.created_at,
            updated_at=datetime.now(),
        )
        controllers[index] = updated
        self._save(controllers)
        return updated.to_public()

    def delete_controller(self, controller_id: str) -> None:
        if controller_id == DEFAULT_CONTROLLER_ID:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Default controller is configured through environment variables and cannot be deleted",
            )

        controllers = self._load()
        index = self._find_index(controllers, controller_id)
        del controllers[index]
        self._save(controllers)

    def get_public(self, controller_id: str) -> ControllerPublic:
        if controller_id == DEFAULT_CONTROLLER_ID:
            return self.default_controller()
        controller = self._get_stored(controller_id)
        return controller.to_public()

    def settings_for(self, controller_id: str) -> Settings:
        if controller_id == DEFAULT_CONTROLLER_ID:
            return self._settings
        controller = self._get_stored(controller_id)
        return Settings(
            UNIFI_MOCK_MODE=controller.mock_mode,
            UNIFI_BASE_URL=controller.base_url,
            UNIFI_USERNAME=controller.username,
            UNIFI_PASSWORD=controller.password,
            UNIFI_SITE=controller.site,
            UNIFI_VERIFY_SSL=controller.verify_ssl,
            UNIFI_TIMEOUT_SECONDS=self._settings.unifi_timeout_seconds,
            ACTIONS_ENABLED=self._settings.actions_enabled,
            ACTIONS_REQUIRE_APPROVAL=self._settings.actions_require_approval,
            OPTIMIZER_CLIENT_OVERLOAD_THRESHOLD=self._settings.optimizer_client_overload_threshold,
            OPTIMIZER_CHANNEL_UTIL_THRESHOLD=self._settings.optimizer_channel_util_threshold,
            OPTIMIZER_WEAK_RSSI_THRESHOLD=self._settings.optimizer_weak_rssi_threshold,
            OPTIMIZER_WEAK_RSSI_MIN_CLIENTS=self._settings.optimizer_weak_rssi_min_clients,
            OPTIMIZER_HIGH_RETRY_THRESHOLD=self._settings.optimizer_high_retry_threshold,
            OPTIMIZER_STALE_FIRMWARE_BASELINE=self._settings.optimizer_stale_firmware_baseline,
        )

    def _get_stored(self, controller_id: str) -> StoredController:
        for controller in self._load():
            if controller.id == controller_id:
                return controller
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Controller '{controller_id}' not found",
        )

    def _find_index(self, controllers: list[StoredController], controller_id: str) -> int:
        for index, controller in enumerate(controllers):
            if controller.id == controller_id:
                return index
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Controller '{controller_id}' not found",
        )

    def _load(self) -> list[StoredController]:
        if not self._path.exists():
            return []
        data = json.loads(self._path.read_text(encoding="utf-8"))
        return [StoredController.model_validate(item) for item in data.get("controllers", [])]

    def _save(self, controllers: list[StoredController]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "controllers": [controller.model_dump(mode="json") for controller in controllers]
        }
        self._path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        try:
            os.chmod(self._path, 0o600)
        except OSError:
            pass

