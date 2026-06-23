"""Shared firmware version parsing and comparison helpers."""

from __future__ import annotations


def normalize_firmware_version(version: str) -> tuple[int, ...]:
    """Parse Ubiquiti firmware strings into comparable numeric tuples.

    Handles common controller vs catalog formats, e.g.:
    - ``6.8.2.15592`` (installed on device)
    - ``v6.8.2+15592`` (Ubiquiti firmware catalog)
    """
    cleaned = version.strip().lstrip("vV")
    cleaned = cleaned.replace("+", ".")
    parts: list[int] = []
    for segment in cleaned.split("."):
        digits = "".join(c for c in segment if c.isdigit())
        if digits:
            parts.append(int(digits))
    return tuple(parts) if parts else (0,)


def _parse_firmware_version(version: str) -> tuple[int, ...]:
    return normalize_firmware_version(version)


def compare_firmware(version: str, baseline: str) -> int:
    """Return -1 if version < baseline, 0 if equal, 1 if greater."""
    v = normalize_firmware_version(version)
    b = normalize_firmware_version(baseline)
    # Pad shorter tuples so build numbers compare correctly (6.8.2 == 6.8.2.0).
    width = max(len(v), len(b))
    v = v + (0,) * (width - len(v))
    b = b + (0,) * (width - len(b))
    if v < b:
        return -1
    if v > b:
        return 1
    return 0
