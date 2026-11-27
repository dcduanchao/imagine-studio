#!/usr/bin/env bash
set -Eeuo pipefail
api_pid=""
worker_pid=""
shutdown() {
  trap '' TERM INT
  if [[ -n "$api_pid" ]]; then kill -TERM "$api_pid" 2>/dev/null || true; fi
  if [[ -n "$worker_pid" ]]; then kill -TERM "$worker_pid" 2>/dev/null || true; fi
  if [[ -n "$api_pid" ]]; then wait "$api_pid" || true; fi
  if [[ -n "$worker_pid" ]]; then wait "$worker_pid" || true; fi
}
trap 'shutdown; exit 0' TERM INT
python -c 'from app.db import init; init(); from app.recovery import recover; recover()'
uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1 &
api_pid=$!
celery -A app.worker.celery worker --concurrency=1 --loglevel=WARNING &
worker_pid=$!
# If either process exits unexpectedly, terminate its sibling and let Docker restart the app.
set +e
wait -n "$api_pid" "$worker_pid"
set -e
shutdown
exit 1
