"""Verify local Ollama model generation without shell JSON quoting."""

from __future__ import annotations

import json
import urllib.request


payload = {
    "model": "qwen2.5:0.5b-instruct",
    "prompt": "Reply with exactly: ok",
    "stream": False,
    "options": {"temperature": 0.1, "num_predict": 20},
}

request = urllib.request.Request(
    "http://localhost:11434/api/generate",
    data=json.dumps(payload).encode("utf-8"),
    headers={"Content-Type": "application/json"},
)

with urllib.request.urlopen(request, timeout=240) as response:
    data = json.loads(response.read().decode("utf-8"))

print(f"model={data.get('model')}")
print(f"response={data.get('response', '').strip()}")
