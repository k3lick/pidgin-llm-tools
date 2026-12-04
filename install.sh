#!/usr/bin/env bash
# pidgin-llm-tools installer / starter — bash + Termux.
# Usage:
#   bash install.sh              install (check python, create .env) and start
#   bash install.sh --start-only just start the server
set -e
cd "$(dirname "$0")"

START_ONLY=0
if [ "${1:-}" = "--start-only" ]; then
  START_ONLY=1
fi

# Find a Python 3 interpreter.
PY=""
for candidate in python3 python; do
  if command -v "$candidate" >/dev/null 2>&1; then
    PY="$candidate"
    break
  fi
done
if [ -z "$PY" ]; then
  echo "Error: Python 3 not found. Install it first (Termux: pkg install python)." >&2
  exit 1
fi

if [ "$START_ONLY" -eq 0 ]; then
  # Create .env from the example if it does not exist yet. Your key goes in
  # .env only — never commit it, never share it.
  if [ ! -f .env ]; then
    cp .env.example .env
    echo "Created .env from .env.example (no key set — offline phrasebook mode)."
    echo "To enable AI translation, edit .env and set OPENAI_API_KEY."
  fi
fi

# Stop any previous instance started by this script.
if [ -f .pid ]; then
  OLD_PID="$(cat .pid 2>/dev/null || true)"
  if [ -n "$OLD_PID" ] && kill -0 "$OLD_PID" 2>/dev/null; then
    kill "$OLD_PID" 2>/dev/null || true
    sleep 1
  fi
  rm -f .pid
fi

mkdir -p logs
nohup "$PY" server.py > logs/server.log 2>&1 &
echo $! > .pid

# Give it a moment, then report.
sleep 2
PORT_LINE="$(grep -E '^PORT=' .env 2>/dev/null | tail -n 1 | cut -d= -f2 | tr -d ' \r')"
PORT="${PORT_LINE:-8000}"
if kill -0 "$(cat .pid)" 2>/dev/null; then
  echo "pidgin-llm-tools is running."
  echo "Local URL: http://127.0.0.1:${PORT}"
  echo "Stop it with: bash stop.sh"
else
  echo "Server failed to start — see logs/server.log" >&2
  exit 1
fi
