from pathlib import Path


path = Path(".env")
lines = path.read_text(encoding="utf-8").splitlines()
updates = {
    "AI_ENABLED": "true",
    "AI_WATCH_ENABLED": "true",
    "AI_PROVIDER": "ollama",
    "AI_BASE_URL": "http://localhost:11434",
    "AI_MODEL": "qwen2.5:0.5b-instruct",
    "AI_TIMEOUT_SECONDS": "120",
    "AI_WATCH_INTERVAL_SECONDS": "300",
    "AI_WATCH_INCLUDE_MONITORING_TREND": "true",
    "AI_WATCH_TREND_SAMPLES": "6",
    "AI_WATCH_INCLUDE_RULE_FINDINGS": "true",
    "AI_WATCH_MIN_UTIL_TRIGGER": "0",
    "AI_WATCH_OFFLINE_TRIGGER": "true",
    "AI_WATCH_SKIP_IF_UNCHANGED": "true",
    "AI_WATCH_TEMPERATURE": "0.2",
    "AI_WATCH_MAX_TOKENS": "800",
}
seen: set[str] = set()
updated: list[str] = []

for line in lines:
    key = line.split("=", 1)[0] if "=" in line else None
    if key in updates:
        updated.append(f"{key}={updates[key]}")
        seen.add(key)
    else:
        updated.append(line)

for key, value in updates.items():
    if key not in seen:
        updated.append(f"{key}={value}")

path.write_text("\n".join(updated) + "\n", encoding="utf-8")
