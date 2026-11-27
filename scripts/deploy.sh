#!/usr/bin/env bash
# Run from any directory. Update only this Compose project; keep persistent volumes.
set -Eeuo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
log(){ printf '\n[%s] %s\n' "$(date '+%F %T')" "$*"; }
die(){ printf 'ERROR: %s\n' "$*" >&2; exit 1; }
for cmd in git docker curl flock python3; do command -v "$cmd" >/dev/null || die "Missing command: $cmd"; done
docker compose version >/dev/null
docker info >/dev/null
exec 9> "$(git rev-parse --git-path imagine-deploy.lock)"
flock -n 9 || die "Another deployment is running"
[[ "$(git branch --show-current)" == main ]] || die "Switch to main first"
git diff --quiet && git diff --cached --quiet || die "Local tracked changes exist; commit or stash first"
old="$(git rev-parse HEAD)"
trap 'rc=$?; printf "\nDeployment failed (exit %s). Previous revision: %s\n" "$rc" "$old" >&2; docker compose ps || true; exit "$rc"' ERR
log "1/7 Fetch latest main"
git pull --ff-only origin main
new="$(git rev-parse HEAD)"
log "Revision: $old -> $new"
if [[ ! -f .env ]]; then
  log "First installation: initialize local credentials"
  sh scripts/init-local.sh
fi
[[ -s secrets/provider.key ]] || die "Missing provider encryption key. Restore it from backup; do not replace an existing key."
docker compose config --quiet
project="$(docker compose config --format json | python3 -c 'import json,sys; print(json.load(sys.stdin)["name"])')"
# Record image IDs of this project's old application containers before rebuilding.
old_images=()
while IFS= read -r cid; do
  [[ -n "$cid" ]] || continue
  image_id="$(docker inspect --format '{{.Image}}' "$cid")"
  old_images+=("$image_id")
done < <(
  for service in app web api worker; do
    docker ps -aq --filter "label=com.docker.compose.project=$project" --filter "label=com.docker.compose.service=$service"
  done
)
log "2/7 Build new images before stopping the old service"
docker compose build --pull
log "3/7 Stop old app services; drain running worker"
# Select containers using Compose's project label, not global name matching.
stop_service() {
  local service="$1" timeout="$2" ids
  ids="$(docker ps -q --filter "label=com.docker.compose.project=$project" --filter "label=com.docker.compose.service=$service")"
  if [[ -n "$ids" ]]; then
    # Docker IDs contain no whitespace except the list separators.
    docker stop -t "$timeout" $ids
  fi
}
stop_service web 30
stop_service api 30
stop_service worker 510
stop_service app 510
log "4/7 Start new containers; retain database, Redis and all volumes"
docker compose up -d --no-build --remove-orphans
log "5/7 Verify health"
# Use Compose port mapping rather than sourcing .env as shell code.
mapping="$(docker compose port app 8000)"
port="${mapping##*:}"
[[ "$port" =~ ^[0-9]+$ ]] || die "Cannot determine published web port"
# Probe loopback by default; override if bound to a specific non-loopback address.
probe="${STUDIO_HEALTH_URL:-http://127.0.0.1:$port/api/health}"
healthy=0
for ((i=0;i<60;i++)); do
  if curl --noproxy '*' -fsS --connect-timeout 2 --max-time 4 "$probe" | grep -Eq '"status"[[:space:]]*:[[:space:]]*"ok"'; then
    healthy=1; break
  fi
  sleep 2
done
if (( !healthy )); then
  docker compose ps
  docker compose logs --tail=60 app
  die "Health check failed; inspect logs. No automatic rollback or volume deletion."
fi
log "6/7 Remove retired project images after successful health check"
# Never force removal, prune globally, or touch database/Redis images or volumes.
for service in web api worker; do
  tag="$project-$service:latest"
  if docker image inspect "$tag" >/dev/null 2>&1; then
    docker image rm "$tag" || log "Retaining $tag (still in use or removal failed)"
  fi
done
# Remove previous application image IDs only if they are now untagged and unused.
for image_id in "${old_images[@]}"; do
  if docker image inspect "$image_id" >/dev/null 2>&1; then
    tags="$(docker image inspect --format '{{len .RepoTags}}' "$image_id")"
    if [[ "$tags" == 0 ]] && [[ -z "$(docker ps -aq --filter "ancestor=$image_id")" ]]; then
      docker image rm "$image_id" || log "Retaining $image_id (removal failed)"
    fi
  fi
done
log "7/7 Deployment complete"
docker compose ps
printf '\nRevision: %s\nPublished HTTP port: %s\nUse HTTPS before entering passwords or API tokens over the internet.\n' "$new" "$port"
