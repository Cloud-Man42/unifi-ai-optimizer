"""Ubiquiti firmware catalog lookup and local firmware cache."""

from __future__ import annotations

import hashlib
import logging
from datetime import datetime, timedelta
from typing import Any

import httpx

from app.config import Settings
from app.models import FirmwareRelease
from app.firmware_utils import compare_firmware

logger = logging.getLogger(__name__)

FW_UPDATE_BASE = "https://fw-update.ubnt.com/api/firmware"

# Display model name -> Ubiquiti platform code for fw-update API.
MODEL_TO_PLATFORM: dict[str, str] = {
    "U6-Pro": "UAP6",
    "U6-LR": "UAP6",
    "U6-Lite": "UAL6",
    "U6-Mesh": "UAM6",
    "U6-Extender": "UAE6",
    "UAP-AC-Pro": "U7PG2",
    "UAP-AC-Lite": "U7LT",
    "UAP-AC-LR": "U7LR",
    "UAP-AC-M": "U7MSH",
    "UAP-AC-M-Pro": "U7MP",
    "UAP-AC-IW": "U7IW",
    "UAP-AC-IW-Pro": "U7IWP",
    "UAP-AC-Outdoor": "U7O",
    "UAP-nanoHD": "U7ND",
    "UAP-FlexHD": "U7F",
    "UAP-XG": "UCXG",
    "UAP-XG-Mesh": "UCMSH",
}

# Internal board revision codes from stat/device.
BOARD_REV_TO_PLATFORM: dict[str, str] = {
    "UAP6": "UAP6",
    "UAL6": "UAL6",
    "UAM6": "UAM6",
    "UAE6": "UAE6",
    "UALR6": "UAP6",
    "UALR6v2": "UAP6",
    "UALR6v3": "UAP6",
    "U7PG2": "U7PG2",
    "U7LT": "U7LT",
    "U7LR": "U7LR",
    "U7MSH": "U7MSH",
    "U7MP": "U7MP",
    "U7IW": "U7IW",
    "U7IWP": "U7IWP",
    "U7O": "U7O",
    "U7ND": "U7ND",
    "U7F": "U7F",
    "UCXG": "UCXG",
    "UCMSH": "UCMSH",
    "BZ2": "BZ2",
    "BZ2LR": "BZ2LR",
}

MOCK_FIRMWARE_RELEASES: dict[str, FirmwareRelease] = {
    "UAP6": FirmwareRelease(
        platform="UAP6",
        version="7.0.80",
        download_url="https://fw-download.ubnt.com/data/unifi-firmware/mock-uap6.bin",
        channel="release",
        fetched_at=datetime.now(),
    ),
    "UAL6": FirmwareRelease(
        platform="UAL6",
        version="7.0.80",
        download_url="https://fw-download.ubnt.com/data/unifi-firmware/mock-ual6.bin",
        channel="release",
        fetched_at=datetime.now(),
    ),
    "UAM6": FirmwareRelease(
        platform="UAM6",
        version="7.0.80",
        download_url="https://fw-download.ubnt.com/data/unifi-firmware/mock-uam6.bin",
        channel="release",
        fetched_at=datetime.now(),
    ),
    "U7PG2": FirmwareRelease(
        platform="U7PG2",
        version="7.0.80",
        download_url="https://fw-download.ubnt.com/data/unifi-firmware/mock-u7pg2.bin",
        channel="release",
        fetched_at=datetime.now(),
    ),
}


class FirmwareCatalogError(Exception):
    """Firmware catalog lookup or download failed."""


def resolve_platform_code(model: str, board_rev: str | None = None) -> str | None:
    """Map a UniFi AP model or board revision to a Ubiquiti platform code."""
    if board_rev:
        normalized = board_rev.strip()
        if normalized in BOARD_REV_TO_PLATFORM:
            return BOARD_REV_TO_PLATFORM[normalized]
        if normalized in MODEL_TO_PLATFORM.values():
            return normalized
    normalized_model = model.strip()
    if normalized_model in MODEL_TO_PLATFORM:
        return MODEL_TO_PLATFORM[normalized_model]
    # Some controllers report internal board/platform codes as the model field.
    if normalized_model in BOARD_REV_TO_PLATFORM:
        return BOARD_REV_TO_PLATFORM[normalized_model]
    if normalized_model in MODEL_TO_PLATFORM.values():
        return normalized_model
    return None


def _parse_firmware_entry(entry: dict[str, Any], platform: str, channel: str) -> FirmwareRelease | None:
    version = entry.get("version")
    if not version:
        return None
    links = entry.get("_links") or {}
    data_link = links.get("data") or {}
    download_url = data_link.get("href")
    if not download_url:
        return None
    return FirmwareRelease(
        platform=platform,
        version=str(version),
        download_url=str(download_url),
        channel=channel,
        fetched_at=datetime.now(),
    )


class FirmwareCatalog:
    """Cached lookup of latest Ubiquiti firmware releases per platform."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._cache: dict[str, tuple[datetime, FirmwareRelease]] = {}

    def get_latest(self, platform_code: str) -> FirmwareRelease:
        if self._settings.unifi_mock_mode:
            release = MOCK_FIRMWARE_RELEASES.get(platform_code)
            if release is None:
                raise FirmwareCatalogError(f"No mock firmware release for platform '{platform_code}'")
            return release

        cached = self._cache.get(platform_code)
        if cached is not None:
            fetched_at, release = cached
            if datetime.now() - fetched_at < timedelta(seconds=self._settings.firmware_catalog_ttl_seconds):
                return release

        release = self._fetch_latest(platform_code)
        self._cache[platform_code] = (datetime.now(), release)
        return release

    def _fetch_latest(self, platform_code: str) -> FirmwareRelease:
        params: list[tuple[str, str]] = [
            ("filter", "eq~~product~~unifi-firmware"),
            ("filter", f"eq~~channel~~{self._settings.firmware_channel}"),
            ("filter", f"eq~~platform~~{platform_code}"),
            ("sort", "-version"),
            ("limit", "1"),
        ]
        try:
            with httpx.Client(timeout=self._settings.unifi_timeout_seconds) as client:
                response = client.get(FW_UPDATE_BASE, params=params)
        except httpx.RequestError as exc:
            raise FirmwareCatalogError(f"Failed to reach Ubiquiti firmware API: {exc}") from exc

        if response.status_code >= 400:
            raise FirmwareCatalogError(
                f"Ubiquiti firmware API returned HTTP {response.status_code}"
            )

        try:
            payload = response.json()
        except ValueError as exc:
            raise FirmwareCatalogError("Invalid JSON from Ubiquiti firmware API") from exc

        embedded = payload.get("_embedded") or {}
        firmware_entries = embedded.get("firmware") or []
        if not firmware_entries:
            raise FirmwareCatalogError(f"No firmware release found for platform '{platform_code}'")

        release = _parse_firmware_entry(
            firmware_entries[0],
            platform_code,
            self._settings.firmware_channel,
        )
        if release is None:
            raise FirmwareCatalogError(f"Malformed firmware entry for platform '{platform_code}'")
        return release

    def is_stale(self, installed_firmware: str, platform_code: str) -> tuple[bool, str]:
        """Return whether installed firmware is below latest, with comparison target version."""
        try:
            latest = self.get_latest(platform_code)
            return compare_firmware(installed_firmware, latest.version) < 0, latest.version
        except FirmwareCatalogError:
            baseline = self._settings.optimizer_stale_firmware_baseline
            return compare_firmware(installed_firmware, baseline) < 0, baseline

    def download_firmware(self, download_url: str, platform_code: str, version: str) -> dict[str, Any]:
        """Download firmware binary to local cache and return audit metadata."""
        cache_dir = self._settings.firmware_cache_dir
        cache_dir.mkdir(parents=True, exist_ok=True)
        filename = f"{platform_code}-{version}.bin"
        target_path = cache_dir / filename

        if target_path.exists() and target_path.stat().st_size > 0:
            data = target_path.read_bytes()
            return {
                "path": str(target_path),
                "size_bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
                "cached": True,
            }

        if self._settings.unifi_mock_mode:
            mock_data = b"MOCK_FIRMWARE_BINARY"
            target_path.write_bytes(mock_data)
            return {
                "path": str(target_path),
                "size_bytes": len(mock_data),
                "sha256": hashlib.sha256(mock_data).hexdigest(),
                "cached": False,
            }

        try:
            with httpx.Client(timeout=self._settings.unifi_timeout_seconds, follow_redirects=True) as client:
                with client.stream("GET", download_url) as response:
                    if response.status_code >= 400:
                        raise FirmwareCatalogError(
                            f"Firmware download failed with HTTP {response.status_code}"
                        )
                    hasher = hashlib.sha256()
                    size = 0
                    with target_path.open("wb") as handle:
                        for chunk in response.iter_bytes():
                            handle.write(chunk)
                            hasher.update(chunk)
                            size += len(chunk)
        except httpx.RequestError as exc:
            raise FirmwareCatalogError(f"Firmware download failed: {exc}") from exc

        return {
            "path": str(target_path),
            "size_bytes": size,
            "sha256": hasher.hexdigest(),
            "cached": False,
        }


def get_firmware_catalog(settings: Settings) -> FirmwareCatalog:
    return FirmwareCatalog(settings)
