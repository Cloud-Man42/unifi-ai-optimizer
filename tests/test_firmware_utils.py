"""Tests for firmware version normalization and comparison."""

import pytest

from app.firmware_utils import compare_firmware, normalize_firmware_version


@pytest.mark.parametrize(
    ("version", "expected"),
    [
        ("7.0.80", (7, 0, 80)),
        ("6.8.2.15592", (6, 8, 2, 15592)),
        ("v6.8.2+15592", (6, 8, 2, 15592)),
        ("V6.8.2+15592", (6, 8, 2, 15592)),
    ],
)
def test_normalize_firmware_version(version, expected):
    assert normalize_firmware_version(version) == expected


@pytest.mark.parametrize(
    ("version", "baseline", "expected"),
    [
        ("7.0.80", "7.0.23", 1),
        ("7.0.23", "7.0.23", 0),
        ("6.5.55", "7.0.23", -1),
        ("unknown", "7.0.23", -1),
        ("6.8.2.15592", "v6.8.2+15592", 0),
        ("v6.8.2+15592", "6.8.2.15592", 0),
        ("6.8.2", "6.8.2.0", 0),
    ],
)
def test_compare_firmware(version, baseline, expected):
    assert compare_firmware(version, baseline) == expected
