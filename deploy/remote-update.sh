#!/usr/bin/env bash
set -euo pipefail

APP_DIR="${APP_DIR:-/opt/unifi-ai-optimizer}"
ARCHIVE="${1:-/tmp/unifi-ai-optimizer.tgz}"
TMP_DIR="/tmp/unifi-ai-optimizer-deploy"
VERIFY_BASE_URL="${VERIFY_BASE_URL:-https://127.0.0.1:8080}"

rm -rf "${TMP_DIR}"
mkdir -p "${TMP_DIR}"
tar -xzf "${ARCHIVE}" -C "${TMP_DIR}"

systemctl --user stop unifi-ai-optimizer.service

rsync -a --delete \
  --exclude='.env' \
  --exclude='certs/' \
  --exclude='storage/' \
  --exclude='.venv/' \
  "${TMP_DIR}/unifi-ai-optimizer/" "${APP_DIR}/"

cd "${APP_DIR}"
.venv/bin/pip install -r requirements.txt

cd frontend
npm ci
npm run build

cd "${APP_DIR}"
systemctl --user restart unifi-ai-optimizer.service
sleep 3

echo "==> health"
curl -sk "${VERIFY_BASE_URL}/health"
echo
echo "==> firmware catalog"
curl -sk "${VERIFY_BASE_URL}/firmware/catalog?model=U6-Mesh"
echo
echo "==> optimizer"
curl -sk "${VERIFY_BASE_URL}/optimizer/analyze" | python3 -c "import sys,json; d=json.load(sys.stdin); print('recommendations', len(d['recommendations']))"
