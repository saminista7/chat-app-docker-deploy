#!/usr/bin/env bash
# Deploy a new image tag on a single Docker host, and go back to the last good tag if the
# new one does not become healthy.
#
#   ./scripts/deploy.sh v2
#
# This replaces the app containers, so connected users are dropped for a few seconds and
# their browsers have to reconnect. It is a simple restart deploy, not a zero downtime one.
set -euo pipefail

NEW_TAG="${1:?usage: deploy.sh <image tag>}"
STATE_FILE=".deployed_tag"
PREVIOUS_TAG="$(cat "$STATE_FILE" 2>/dev/null || true)"

start() {
  # --wait blocks until every app container reports healthy, or fails after the timeout.
  APP_TAG="$1" docker compose up -d --no-build --no-deps --wait --wait-timeout 60 app
}

reload_proxy() {
  # The app containers have new addresses now; nginx only looks them up on (re)load.
  docker compose exec -T nginx nginx -s reload
}

echo "Deploying $NEW_TAG (currently running: ${PREVIOUS_TAG:-nothing recorded})"

if start "$NEW_TAG"; then
  reload_proxy
  sleep 2
  if curl -fsS --retry 5 --retry-delay 2 --retry-all-errors http://localhost:8080/healthz >/dev/null; then
    echo "$NEW_TAG" > "$STATE_FILE"
    echo "Deployed $NEW_TAG"
    exit 0
  fi
  echo "App containers are healthy but the site is not answering through nginx"
fi

echo "Deploy of $NEW_TAG failed"
if [ -z "$PREVIOUS_TAG" ]; then
  echo "No previous tag recorded, nothing to roll back to"
  exit 1
fi

echo "Rolling back to $PREVIOUS_TAG"
start "$PREVIOUS_TAG"
reload_proxy
curl -fsS --retry 5 --retry-delay 2 --retry-all-errors http://localhost:8080/healthz >/dev/null
echo "Rolled back to $PREVIOUS_TAG"
exit 1
