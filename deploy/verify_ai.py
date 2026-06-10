"""Verify HTTPS AI explanation endpoint on the deployment host."""

from __future__ import annotations

import json
import os
import ssl
import urllib.request


BASE_URL = os.environ.get("VERIFY_BASE_URL", "https://127.0.0.1:8080")
SSL_CONTEXT = ssl._create_unverified_context()


def request_json(path: str, payload: dict | None = None) -> dict:
    data = None
    headers = {"Accept": "application/json"}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(f"{BASE_URL}{path}", data=data, headers=headers)
    with urllib.request.urlopen(request, timeout=180, context=SSL_CONTEXT) as response:
        return json.loads(response.read().decode("utf-8"))


analysis = request_json("/optimizer/analyze")
recommendation_id = analysis["recommendations"][0]["id"]
explanation = request_json("/ai/explain", {"recommendation_id": recommendation_id})

print(f"recommendation_id={recommendation_id}")
print(f"provider={explanation['provider']}")
print(f"model={explanation['model']}")
print(f"explanation_chars={len(explanation['explanation'])}")
print(explanation["explanation"][:500])
