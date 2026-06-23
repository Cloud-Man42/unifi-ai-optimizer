"""Probe UniFi site management settings for SSH credential fields.

Run against a live controller to document which fields are returned:

    UNIFI_BASE_URL=https://wlc:8443 UNIFI_USERNAME=admin UNIFI_PASSWORD=secret \\
        python deploy/probe_ssh_mgmt.py

Expected fields (names vary by controller version):
- x_ssh_enabled / ssh_enabled
- x_ssh_username / ssh_username
- x_ssh_password / ssh_password (may be absent or write-only on some versions)
- x_ssh_sha512passwd (hash for change detection)
- x_ssh_auth_password_enabled
"""

from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.config import Settings
from app.unifi_client import create_unifi_client

SENSITIVE_KEYS = {"x_ssh_password", "ssh_password", "password"}


def redact(payload: dict) -> dict:
    redacted: dict = {}
    for key, value in payload.items():
        if key in SENSITIVE_KEYS and value:
            redacted[key] = "<redacted>"
        elif isinstance(value, dict):
            redacted[key] = redact(value)
        else:
            redacted[key] = value
    return redacted


def main() -> None:
    settings = Settings()
    client = create_unifi_client(settings)
    if not settings.unifi_mock_mode:
        client.login()
    try:
        raw = client.get_site_mgmt_settings()
    finally:
        if not settings.unifi_mock_mode:
            client.logout()

    safe = redact(raw)
    print(json.dumps(safe, indent=2, default=str))
    password_keys = [key for key in ("x_ssh_password", "ssh_password") if raw.get(key)]
    hash_keys = [key for key in ("x_ssh_sha512passwd", "ssh_sha512passwd") if raw.get(key)]
    print("\nSummary:")
    print(f"  password field present: {bool(password_keys)} ({', '.join(password_keys) or 'none'})")
    print(f"  hash field present: {bool(hash_keys)} ({', '.join(hash_keys) or 'none'})")
    username = raw.get("x_ssh_username") or raw.get("ssh_username")
    print(f"  username: {username!r}")


if __name__ == "__main__":
    main()
