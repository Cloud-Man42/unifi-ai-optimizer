import json
import os
import ssl
import urllib.request

from app.config import get_settings


settings = get_settings()
print(f"ACTIONS_ENABLED={settings.actions_enabled}")
print(f"ACTIONS_REQUIRE_APPROVAL={settings.actions_require_approval}")
print(f"ACTION_AUDIT_PATH={settings.action_audit_path}")
print(f"BACKUP_DIR={settings.backup_dir}")

context = ssl._create_unverified_context()
base_url = os.environ.get("VERIFY_BASE_URL", "https://127.0.0.1:8080")

with urllib.request.urlopen(f"{base_url}/openapi.json", timeout=10, context=context) as response:
    spec = json.load(response)

for path in ("/actions/propose", "/actions/approve", "/actions/execute", "/actions/rollback"):
    print(f"{path}={path in spec['paths']}")
