# UniFi AI Optimizer

AI-native, read-only management and optimization tool for Ubiquiti UniFi Network Controller (Wireless/WLC).

## What it does

- Collects AP, client, WLAN, event, and alarm inventory from a UniFi controller
- Manages multiple UniFi controllers/WLCs from a web UI
- Runs a traceable rule-based optimizer that produces actionable recommendations
- Uses a local Ollama/Qwen model to explain findings and change plans without sending data off-box
- Proposes, approves, executes, and rolls back one safe write action: set 2.4 GHz channel width to 20 MHz
- Works out of the box in **mock mode** with realistic lab data

## Architecture

```
Client (Web UI / curl / Swagger)
        │
        ▼
   FastAPI (main.py)
   ├── /inventory/*  → unifi_client.py → mock_data.py | Legacy API :8443
   ├── /controllers/* → controller registry + scoped inventory/analysis
   ├── /optimizer/*  → optimizer.py (10 rules)
   ├── /ai/*         → ai_client.py → local Ollama/Qwen explanations
   └── /actions/*    → actions.py (proposal, approval, backup, execute, rollback)
```

## Security model

| Principle | Implementation |
|-----------|----------------|
| Read-only first | Write actions are behind `ACTIONS_ENABLED` and approval |
| No auto-changes | `ACTIONS_ENABLED=false` by default |
| Approval required | `ACTIONS_REQUIRE_APPROVAL=true` |
| Traceable recommendations | Every finding includes `rule_id`, `evidence`, `confidence_score` |
| Local AI only | AI explanations use the configured local provider, defaulting to Ollama |
| AI is read-only | The model can explain findings but cannot execute WLC changes |
| Backup before change | Device config is stored under `BACKUP_DIR` before write |
| Audit log | Backup, execute failure/success, and rollback are written to `ACTION_AUDIT_PATH` |
| Rollback | `POST /actions/rollback` restores the backed-up `radio_table` |

## Installation

### Requirements

- Python 3.11+
- pip
- Node.js 22+ and npm (for frontend unit tests)

### Local setup

```bash
cd unifi-ai-optimizer
python -m venv .venv

# Windows
.venv\Scripts\activate

# Linux/macOS
source .venv/bin/activate

pip install -r requirements.txt
cp .env.example .env
```

### Run locally

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8080 --reload \
  --ssl-keyfile certs/unifi-ai-optimizer.key \
  --ssl-certfile certs/unifi-ai-optimizer.crt
```

Open Swagger UI: https://localhost:8080/docs
Open Web UI: https://localhost:8080/ui

### Docker Compose

```bash
cp .env.example .env
docker compose up -d --build
curl -k https://localhost:8080/health
```

## Environment variables

| Variable | Default | Description |
|----------|---------|-------------|
| `APP_NAME` | UniFi AI Optimizer | Application name |
| `APP_VERSION` | 0.1.0 | Version string |
| `HOST` | 0.0.0.0 | Bind host |
| `PORT` | 8080 | Bind port |
| `LOG_LEVEL` | INFO | Log level |
| `UNIFI_MOCK_MODE` | **true** | Use mock data (no controller needed) |
| `UNIFI_BASE_URL` | https://192.168.1.1:8443 | Controller URL |
| `UNIFI_USERNAME` | (empty) | Legacy API username |
| `UNIFI_PASSWORD` | (empty) | Legacy API password |
| `UNIFI_SITE` | default | Site ID |
| `UNIFI_VERIFY_SSL` | false | Verify SSL certificate |
| `UNIFI_TIMEOUT_SECONDS` | 15 | HTTP timeout |
| `UNIFI_MOCK_FALLBACK` | false | Fall back to mock on live errors |
| `CONTROLLER_STORE_PATH` | storage/controllers.json | Server-local multi-controller registry |
| `ACTIONS_ENABLED` | **false** | Enable write actions; keep false until operators are ready |
| `ACTIONS_REQUIRE_APPROVAL` | **true** | Require approval before execute |
| `ACTION_AUDIT_PATH` | storage/action_audit.json | Local JSON audit log for action events |
| `BACKUP_DIR` | storage/backups | Local directory for action backups |
| `AI_ENABLED` | **false** | Enable local AI explanations |
| `AI_PROVIDER` | ollama | AI provider; currently `ollama` |
| `AI_BASE_URL` | http://localhost:11434 | Local Ollama API URL |
| `AI_MODEL` | qwen2.5:0.5b-instruct | Local model used for explanations on small servers |
| `AI_TIMEOUT_SECONDS` | 60 | AI request timeout |
| `AI_WATCH_ENABLED` | **false** | Enable continuous AI WiFi quality watch |
| `AI_WATCH_INTERVAL_SECONDS` | 300 | Background AI re-evaluation interval (seconds) |
| `AI_WATCH_HISTORY_PATH` | storage/ai_watch_history.json | Stored AI watch history |
| `AI_WATCH_MAX_SAMPLES` | 48 | Max AI assessments kept per controller |
| `AI_WATCH_INCLUDE_MONITORING_TREND` | true | Include recent monitoring snapshots in AI context |
| `AI_WATCH_TREND_SAMPLES` | 6 | Number of monitoring snapshots sent to AI |
| `AI_WATCH_INCLUDE_RULE_FINDINGS` | true | Include optimizer rule findings in AI context |
| `AI_WATCH_MIN_UTIL_TRIGGER` | 0 | Only evaluate when peak util >= this (0 = always) |
| `AI_WATCH_OFFLINE_TRIGGER` | true | Evaluate even below util trigger when APs are offline |
| `AI_WATCH_SKIP_IF_UNCHANGED` | true | Skip AI call when monitoring metrics are unchanged |
| `AI_WATCH_TEMPERATURE` | 0.2 | Ollama temperature for quality watch |
| `AI_WATCH_MAX_TOKENS` | 800 | Max tokens for quality watch response |

## Mock mode

With `UNIFI_MOCK_MODE=true` (default), the app returns fixture data representing a site with:

- 5 access points (1 offline, overloaded AP, stale firmware, overlapping 2.4 GHz channels)
- 20 wireless/wired clients (weak RSSI clusters, high retries, sticky roaming)
- DFS radar events and alarms

All optimizer rules fire against this data without a real controller.

## Connecting to a real UniFi Controller

For **self-hosted Network Application** (legacy API on port 8443):

```env
UNIFI_MOCK_MODE=false
UNIFI_BASE_URL=https://your-controller:8443
UNIFI_USERNAME=your-admin-user
UNIFI_PASSWORD=your-admin-password
UNIFI_SITE=default
UNIFI_VERIFY_SSL=false
```

Legacy API endpoints used:

- `POST /api/login`
- `GET /api/s/{site}/stat/device`
- `GET /api/s/{site}/stat/sta`
- `GET /api/s/{site}/rest/wlanconf`
- `GET /api/s/{site}/stat/event`
- `GET /api/s/{site}/list/alarm`
- `POST /api/logout`

## API examples

```bash
# Status
curl -k https://localhost:8080/

# Health
curl -k https://localhost:8080/health

# Inventory
curl -k https://localhost:8080/inventory/aps
curl -k https://localhost:8080/inventory/clients

# Analysis
curl -k https://localhost:8080/optimizer/analyze
curl -k https://localhost:8080/optimizer/report

# AI explanation for a recommendation
curl -k -X POST https://localhost:8080/ai/explain \
  -H "Content-Type: application/json" \
  -d '{"recommendation_id": "<id-from-analyze>"}'

# Multi-controller
curl -k https://localhost:8080/controllers
curl -k -X POST https://localhost:8080/controllers \
  -H "Content-Type: application/json" \
  -d '{"name":"Branch WLC","base_url":"https://branch:8443","username":"admin","password":"secret","site":"default","verify_ssl":false,"mock_mode":false,"enabled":true}'
curl -k https://localhost:8080/controllers/default/inventory/aps
curl -k https://localhost:8080/controllers/default/optimizer/analyze
curl -k https://localhost:8080/optimizer/analyze-all

# Propose safe action
curl -k -X POST https://localhost:8080/actions/propose \
  -H "Content-Type: application/json" \
  -d '{"recommendation_id": "<id-from-analyze>","controller_id":"default","action_type":"set_2g_channel_width_20"}'

# Approve
curl -k -X POST https://localhost:8080/actions/approve \
  -H "Content-Type: application/json" \
  -d '{"proposal_id": "<proposal-id>","approved_by":"operator"}'

# Execute after approval. Creates backup before the UniFi PUT.
curl -k -X POST https://localhost:8080/actions/execute \
  -H "Content-Type: application/json" \
  -d '{"proposal_id": "<proposal-id>"}'

# Roll back from backup
curl -k -X POST https://localhost:8080/actions/rollback \
  -H "Content-Type: application/json" \
  -d '{"proposal_id": "<proposal-id>","approved_by":"operator"}'
```

## Running tests

Backend tests use pytest and FastAPI dependency overrides. Frontend tests use Vitest with mocked network calls, so neither suite requires a running controller or backend.

```bash
pip install -r requirements.txt
pytest -v

cd frontend
npm install
npm test
npm run typecheck
```

Project rules require unit tests for every new feature or behavior change, including negative cases for validation failures, unavailable dependencies, approval gates, and network errors.

## Web UI

Build the React UI and serve it through FastAPI at `/ui`:

```bash
cd frontend
npm install
npm run build
cd ..
uvicorn app.main:app --host 0.0.0.0 --port 8080 \
  --ssl-keyfile certs/unifi-ai-optimizer.key \
  --ssl-certfile certs/unifi-ai-optimizer.crt
```

The UI lets you view health, select a controller, add additional UniFi WLCs, inspect AP count, run optimizer analysis, and walk through the safe action flow: propose, approve, execute, and rollback. Controller passwords are posted to the backend but are never returned by API responses.

## Local AI setup

Install Ollama on the Linux host and pull the default model:

```bash
curl -fsSL https://ollama.com/install.sh | sh
ollama pull qwen2.5:0.5b-instruct
```

Enable AI explanations in `.env`:

```env
AI_ENABLED=true
AI_PROVIDER=ollama
AI_BASE_URL=http://localhost:11434
AI_MODEL=qwen2.5:0.5b-instruct
```

The AI layer is read-only. It receives optimizer recommendation JSON and returns operator guidance. All writes still require backend whitelisting, backup, approval, and rollback.

Enable continuous AI quality watch in `.env` (requires `AI_ENABLED=true` and `MONITORING_ENABLED=true` for best results):

```env
AI_WATCH_ENABLED=true
AI_WATCH_INTERVAL_SECONDS=300
AI_WATCH_TREND_SAMPLES=6
AI_WATCH_INCLUDE_RULE_FINDINGS=true
AI_WATCH_MIN_UTIL_TRIGGER=0
AI_WATCH_SKIP_IF_UNCHANGED=true
```

The watch service runs in the background, combines live monitoring trends with rule findings, and stores quality scores, concerns, and suggested next steps per controller. Toggle it off anytime with `AI_WATCH_ENABLED=false`.

## Multi-controller storage

Additional controllers are stored in `storage/controllers.json` (or `CONTROLLER_STORE_PATH`) on the server and excluded from git. The file is created with best-effort `0600` permissions on Linux. For high-security production use, replace this local JSON store with an encrypted secret manager.

## What's mocked in MVP

| Component | Mocked? |
|-----------|---------|
| UniFi inventory (default) | Yes |
| Optimizer rules | No — runs on real or mock data |
| Action execution | Real only when `ACTIONS_ENABLED=true`; mock mode simulates UniFi writes |
| Events/alarms (live) | Best effort; mock has fixtures |

## Roadmap

- [ ] Official Integration API (API key auth, UniFi OS v10+)
- [ ] Persistent proposal store (SQLite/Postgres)
- [x] Backup before change + rollback mechanism for 2.4 GHz channel width
- [x] Approval workflow UI
- [ ] LLM-powered explanation layer on top of rule findings
- [ ] Scheduled analysis and alerting
- [ ] Multi-site support

## License

MIT
