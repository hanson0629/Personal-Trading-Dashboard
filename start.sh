#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "Starting Meridian Terminal Backend (FastAPI on :8000)..."
(
  cd "$ROOT_DIR/backend"
  "$ROOT_DIR/backend/.venv/bin/uvicorn" app.main:app --host 127.0.0.1 --port 8000 --reload
) &
BACKEND_PID=$!

cleanup() {
  echo "Stopping Meridian Terminal..."
  kill "$BACKEND_PID" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

echo "Starting Meridian Terminal Frontend (Next.js on :3000)..."
cd "$ROOT_DIR/frontend"
npm run dev
