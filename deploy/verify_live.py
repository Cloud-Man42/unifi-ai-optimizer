"""Verify deployed UniFi AI Optimizer live endpoints."""

from __future__ import annotations

import json
import os
import ssl
import urllib.request
from typing import Any


BASE_URL = os.environ.get("VERIFY_BASE_URL", "https://127.0.0.1:8080")
PATHS = ["/", "/health", "/monitoring/status", "/monitoring/live", "/inventory/aps", "/inventory/clients", "/optimizer/analyze"]
SSL_CONTEXT = ssl._create_unverified_context()


def get_json(path: str) -> tuple[int, dict[str, Any]]:
    with urllib.request.urlopen(f"{BASE_URL}{path}", timeout=10, context=SSL_CONTEXT) as response:
        return response.status, json.loads(response.read().decode("utf-8"))


def summarize(path: str, payload: dict[str, Any]) -> dict[str, Any]:
    if path.startswith("/inventory"):
        return {"source": payload["source"], "count": payload["count"]}
    if path == "/optimizer/analyze":
        return {"source": payload["source"], "recommendations": len(payload["recommendations"])}
    if path == "/monitoring/live":
        return {
            "enabled": payload["status"]["enabled"],
            "interval_seconds": payload["status"]["interval_seconds"],
            "snapshots": len(payload["snapshots"]),
        }
    if path == "/monitoring/status":
        return payload
    return payload


def main() -> None:
    for path in PATHS:
        status, payload = get_json(path)
        print(path, status, summarize(path, payload))


if __name__ == "__main__":
    main()
