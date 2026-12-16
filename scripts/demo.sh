#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
export SQLITE_PATH="$(mktemp -d)/events.db"
export EVENT_BACKEND=sqlite
PORT="${DEMO_PORT:-8765}"
python -m uvicorn services.ingestion.main:app --host 127.0.0.1 --port "$PORT" > "${SQLITE_PATH%/*}/api.log" 2>&1 &
pid=$!
cleanup() { kill "$pid" 2>/dev/null || true; wait "$pid" 2>/dev/null || true; rm -rf "${SQLITE_PATH%/*}"; }
trap cleanup EXIT
for attempt in {1..30}; do
  if ! kill -0 "$pid" 2>/dev/null; then cat "${SQLITE_PATH%/*}/api.log"; exit 1; fi
  if curl -fsS "http://127.0.0.1:$PORT/healthz" >/dev/null 2>&1; then break; fi
  sleep 1
done
curl -fsS "http://127.0.0.1:$PORT/healthz" >/dev/null
python event-generator/generate.py --url "http://127.0.0.1:$PORT" --count 100
python -m pipelines.local_worker
python -m scripts.analytics
