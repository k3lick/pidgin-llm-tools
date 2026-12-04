#!/usr/bin/env bash
# Stop the pidgin-llm-tools server started by install.sh.
set -e
cd "$(dirname "$0")"

if [ -f .pid ]; then
  PID="$(cat .pid 2>/dev/null || true)"
  if [ -n "$PID" ] && kill -0 "$PID" 2>/dev/null; then
    kill "$PID"
    echo "Stopped pidgin-llm-tools (PID $PID)."
  else
    echo "No running server found for the recorded PID."
  fi
  rm -f .pid
else
  echo "No .pid file — nothing to stop."
fi
