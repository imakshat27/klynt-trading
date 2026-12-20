#!/usr/bin/env bash
# Build and roll out one version of Klynt on the production server.
#
#   scripts/deploy.sh <version>      # version = git commit SHA; run from a checkout of it
#
# Steps: build images natively on the server -> back up the database -> start the new version
# (Compose runs migrations first) -> wait for health checks -> on failure, restart the
# previously deployed version. Database migrations are NOT reversed automatically; if a
# migration itself was the problem, restore the pre-deploy backup (docs/deployment.md).
set -euo pipefail

version="${1:?usage: scripts/deploy.sh <version>}"
state_dir="${KLYNT_STATE_DIR:-/opt/klynt}"
env_file="${KLYNT_ENV_FILE:-$state_dir/.env}"
keep_images="${KLYNT_KEEP_IMAGES:-5}"

cd "$(dirname "$0")/.."
[[ -f "$env_file" ]] || { echo "Missing env file $env_file (see docs/deployment.md)" >&2; exit 1; }

compose() {
  local v="$1"; shift
  KLYNT_VERSION="$v" docker compose --project-name klynt --env-file "$env_file" \
    -f docker-compose.yml -f docker-compose.prod.yml "$@"
}

previous="$(cat "$state_dir/deployed-version" 2>/dev/null || true)"
echo "==> Deploying $version (previous: ${previous:-none})"

echo "==> Building images"
compose "$version" build --pull

if docker inspect -f '{{.State.Running}}' klynt-postgres-1 2>/dev/null | grep -q true; then
  echo "==> Backing up database"
  scripts/backup.sh
fi

echo "==> Starting $version (migrations run first)"
if ! compose "$version" up -d --wait --wait-timeout 240 --remove-orphans; then
  echo "!! $version failed its health checks" >&2
  compose "$version" ps >&2 || true
  compose "$version" logs --no-color --tail 80 migrate api web >&2 || true
  if [[ -n "$previous" && "$previous" != "$version" ]]; then
    echo "==> Rolling back to $previous" >&2
    compose "$previous" up -d --wait --wait-timeout 240 --remove-orphans >&2 \
      || echo "!! Rollback also failed; check the server (docs/deployment.md)" >&2
  fi
  exit 1
fi

echo "$version" > "$state_dir/deployed-version"
echo "==> $version is live"

echo "==> Pruning old images (keeping the newest $keep_images versions)"
for repo in klynt/backend klynt/web; do
  docker image ls "$repo" --format '{{.CreatedAt}}\t{{.Tag}}' | sort -r | cut -f2 \
    | grep -v -x -e "$version" -e local | tail -n +"$keep_images" \
    | while read -r tag; do docker image rm "$repo:$tag" >/dev/null && echo "Removed $repo:$tag"; done \
    || true  # nothing to prune is not a failure
done
docker image prune -f >/dev/null
