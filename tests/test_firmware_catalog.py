"""Tests for Ubiquiti firmware catalog lookup and cache."""

from datetime import datetime, timedelta

import httpx
import pytest

from app.config import Settings
from app.firmware_catalog import (
    FirmwareCatalog,
    FirmwareCatalogError,
    MOCK_FIRMWARE_RELEASES,
    resolve_platform_code,
)
from app.models import FirmwareRelease


def test_resolve_platform_code_from_model():
    assert resolve_platform_code("U6-Pro") == "UAP6"
    assert resolve_platform_code("U6-Mesh") == "UAM6"
    assert resolve_platform_code("UAP-AC-Pro") == "U7PG2"


def test_resolve_platform_code_from_board_rev():
    assert resolve_platform_code("Unknown", board_rev="UAM6") == "UAM6"
    assert resolve_platform_code("U6-LR", board_rev="UALR6v3") == "UAP6"


def test_resolve_platform_code_from_internal_model_code():
    # Live controllers sometimes return board/platform codes in the model field.
    assert resolve_platform_code("U7PG2") == "U7PG2"
    assert resolve_platform_code("UAP6") == "UAP6"
    assert resolve_platform_code("U7LT") == "U7LT"


def test_resolve_platform_code_unknown():
    assert resolve_platform_code("Mystery-AP") is None


def test_mock_catalog_returns_release(tmp_path):
    settings = Settings(UNIFI_MOCK_MODE=True, FIRMWARE_CACHE_DIR=tmp_path / "fw")
    catalog = FirmwareCatalog(settings)

    release = catalog.get_latest("UAM6")

    assert release.version == MOCK_FIRMWARE_RELEASES["UAM6"].version
    assert release.download_url.startswith("https://")


def test_mock_catalog_unknown_platform_raises(tmp_path):
    settings = Settings(UNIFI_MOCK_MODE=True, FIRMWARE_CACHE_DIR=tmp_path / "fw")
    catalog = FirmwareCatalog(settings)

    with pytest.raises(FirmwareCatalogError, match="No mock firmware release"):
        catalog.get_latest("UNKNOWN")


def test_catalog_cache_ttl(tmp_path):
    settings = Settings(
        UNIFI_MOCK_MODE=True,
        FIRMWARE_CACHE_DIR=tmp_path / "fw",
        FIRMWARE_CATALOG_TTL_SECONDS=3600,
    )
    catalog = FirmwareCatalog(settings)
    first = catalog.get_latest("UAM6")
    catalog._cache["UAM6"] = (
        datetime.now() - timedelta(seconds=7200),
        FirmwareRelease(
            platform="UAM6",
            version="1.0.0",
            download_url="https://example.test/old.bin",
            channel="release",
            fetched_at=datetime.now(),
        ),
    )
    second = catalog.get_latest("UAM6")
    assert second.version == first.version


def test_is_stale_uses_baseline_when_lookup_fails(tmp_path, monkeypatch):
    settings = Settings(
        UNIFI_MOCK_MODE=False,
        FIRMWARE_CACHE_DIR=tmp_path / "fw",
        OPTIMIZER_STALE_FIRMWARE_BASELINE="7.0.23",
    )
    catalog = FirmwareCatalog(settings)

    def _raise(_platform: str) -> FirmwareRelease:
        raise FirmwareCatalogError("API unavailable")

    monkeypatch.setattr(catalog, "_fetch_latest", _raise)

    is_stale, target = catalog.is_stale("6.5.55", "UAM6")
    assert is_stale is True
    assert target == "7.0.23"


def test_download_firmware_mock_creates_cache_file(tmp_path):
    settings = Settings(UNIFI_MOCK_MODE=True, FIRMWARE_CACHE_DIR=tmp_path / "fw")
    catalog = FirmwareCatalog(settings)
    release = catalog.get_latest("UAM6")

    meta = catalog.download_firmware(release.download_url, "UAM6", release.version)

    assert meta["size_bytes"] > 0
    assert meta["sha256"]
    assert (tmp_path / "fw" / f"UAM6-{release.version}.bin").exists()


def test_fetch_latest_parses_ubiquiti_response(tmp_path, monkeypatch):
    settings = Settings(UNIFI_MOCK_MODE=False, FIRMWARE_CACHE_DIR=tmp_path / "fw")
    catalog = FirmwareCatalog(settings)

    class FakeClient:
        def __init__(self, *_args, **_kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def get(self, _url, params=None):
            return httpx.Response(
                200,
                json={
                    "_embedded": {
                        "firmware": [
                            {
                                "version": "7.0.80",
                                "_links": {
                                    "data": {
                                        "href": "https://fw-download.ubnt.com/data/unifi-firmware/test.bin"
                                    }
                                },
                            }
                        ]
                    }
                },
            )

    monkeypatch.setattr("app.firmware_catalog.httpx.Client", FakeClient)

    release = catalog._fetch_latest("UAM6")

    assert release.version == "7.0.80"
    assert release.download_url.endswith("test.bin")


def test_fetch_latest_network_error(tmp_path, monkeypatch):
    settings = Settings(UNIFI_MOCK_MODE=False, FIRMWARE_CACHE_DIR=tmp_path / "fw")
    catalog = FirmwareCatalog(settings)

    class FailingClient:
        def __init__(self, *_args, **_kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def get(self, _url, params=None):
            raise httpx.RequestError("network down", request=httpx.Request("GET", "https://example.test"))

    monkeypatch.setattr("app.firmware_catalog.httpx.Client", FailingClient)

    with pytest.raises(FirmwareCatalogError, match="Failed to reach"):
        catalog._fetch_latest("UAM6")
