#!/usr/bin/env bash
# Push the ARDEA repo to the OCI host and bring the stack up.
# Run AFTER infra/oci/launch.sh has produced /tmp/ardea-ip.txt.
#
#   GEMINI_API_KEY=... bash infra/oci/deploy.sh [IP]
#
# The repo is private, so we rsync the working tree (sans junk) over SSH rather
# than git-cloning on the box. The A1 is arm64, so it builds the images natively.
set -euo pipefail

IP="${1:-$(cat /tmp/ardea-ip.txt 2>/dev/null || true)}"
[ -z "${IP:-}" ] && { echo "no IP given and /tmp/ardea-ip.txt missing"; exit 1; }
KEY="${HOME}/.ssh/ardea"
SSH="ssh -i $KEY -o StrictHostKeyChecking=accept-new -o ConnectTimeout=10 ubuntu@${IP}"
REPO_ROOT="$(cd "$(dirname "$0")/../.." && pwd)"

echo "== waiting for cloud-init (Docker install) to finish on ${IP} =="
for i in $(seq 1 60); do
  if $SSH 'test -f /opt/ardea/.cloud-init-done' 2>/dev/null; then echo "  ready"; break; fi
  echo "  ($i) not ready yet..."; sleep 10
done

echo "== syncing repo to /opt/ardea =="
rsync -az --delete -e "ssh -i $KEY -o StrictHostKeyChecking=accept-new" \
  --exclude '.git' --exclude '.venv' --exclude 'ui/node_modules' --exclude 'ui/dist' \
  --exclude '__pycache__' --exclude '.pytest_cache' --exclude '.mypy_cache' \
  --exclude '.ruff_cache' --exclude 'data/outputs/*' \
  "$REPO_ROOT/" "ubuntu@${IP}:/opt/ardea/"

echo "== writing .env on host =="
$SSH "cat > /opt/ardea/infra/.env" <<EOF
GEMINI_API_KEY=${GEMINI_API_KEY:-}
ARDEA_LLM=${ARDEA_LLM:-gemini}
ARDEA_LLM_MODEL=${ARDEA_LLM_MODEL:-gemini-2.0-flash}
EOF

echo "== building + starting stack (this takes a few minutes on first build) =="
$SSH "cd /opt/ardea && sudo docker compose \
  -f infra/docker-compose.yml -f infra/oci/docker-compose.override.yml \
  --env-file infra/.env up -d --build"

echo "== status =="
$SSH "sudo docker compose -f /opt/ardea/infra/docker-compose.yml ps"
echo
echo "UI:  http://${IP}:5173"
echo "API: http://${IP}:8000/docs"
