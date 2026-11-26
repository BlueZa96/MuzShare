#!/usr/bin/env bash
# Pull + rebuild HomeMusic on the server. Run from the project root.
# Auth: deploy key at ~/.ssh/id_rsa (GitHub deploy key for this repo).
set -euo pipefail
cd "$(dirname "$0")/.."

echo "==> $(date -Iseconds) deploy HomeMusic"
export GIT_SSH_COMMAND="${GIT_SSH_COMMAND:-ssh -i $HOME/.ssh/id_rsa -o IdentitiesOnly=yes}"
branch="$(git rev-parse --abbrev-ref HEAD)"
git fetch --all --prune
git pull --ff-only origin "$branch"

mkdir -p /srv/storage/music/{library,staging,.trash,.backups/navidrome,.backups/hub}

docker compose -f docker-compose.yml -f docker-compose.server.yml up -d --build
docker image prune -f

echo "==> health"
# Hub has no host port; hit via compose network / published path.
docker compose -f docker-compose.yml -f docker-compose.server.yml exec -T hub \
  python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8080/healthz', timeout=5).read().decode())"
docker compose -f docker-compose.yml -f docker-compose.server.yml ps
echo "==> done"
