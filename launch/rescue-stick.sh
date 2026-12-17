#!/bin/sh
# Start llama-server when a binary and a GGUF are both present, then the agent.
# Use --background from SystemRescue autorun so boot is not blocked.

set -u
ROOT=$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)
cd "$ROOT" || exit 1
export RESCUE_ROOT="$ROOT"
export PYTHONNOUSERSITE=1
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="$ROOT"
mkdir -p "$ROOT/logs"

BACKGROUND=0
OPEN_BROWSER=1
for arg in "$@"; do
  case "$arg" in
    --background) BACKGROUND=1 ;;
    --no-browser) OPEN_BROWSER=0 ;;
  esac
done

if command -v python3 >/dev/null 2>&1; then
  PY=python3
elif command -v python >/dev/null 2>&1; then
  PY=python
else
  echo "Python 3.10+ is not on PATH. The Windows launcher can use runtime/python instead."
  exit 1
fi

MODEL=$("$PY" -s -B -m rescue_agent paths | sed -n 's/^model=//p')
LLAMA=$("$PY" -s -B -m rescue_agent paths | sed -n 's/^llama=//p')
PORT=$("$PY" -s -B -m rescue_agent paths | sed -n 's/^port=//p')
CONTEXT=$("$PY" -s -B -m rescue_agent paths | sed -n 's/^context=//p')
LAYERS=$("$PY" -s -B -m rescue_agent paths | sed -n 's/^gpu_layers=//p')
PORT=${PORT:-8765}

if [ -n "$LLAMA" ] && [ "$LLAMA" != "NONE" ] && [ -n "$MODEL" ] && [ "$MODEL" != "NONE" ]; then
  if ! "$PY" -s -B -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/v1/models', timeout=2)" >/dev/null 2>&1; then
    echo "Starting llama-server. The Ubuntu build may fail on SystemRescue if its libraries do not match."
    "$LLAMA" -m "$MODEL" --host 127.0.0.1 --port 8080 -c "$CONTEXT" -ngl "$LAYERS" >"$ROOT/logs/llama-server.log" 2>&1 &
    echo $! >"$ROOT/logs/llama-server.pid"
  fi
else
  echo "No llama-server binary or GGUF yet. The read-only checklist still runs."
fi

if [ "$OPEN_BROWSER" -eq 1 ] && command -v xdg-open >/dev/null 2>&1; then
  (sleep 1; xdg-open "http://127.0.0.1:${PORT}/" >/dev/null 2>&1) &
fi

if [ "$BACKGROUND" -eq 1 ]; then
  nohup "$PY" -s -B -m rescue_agent serve >"$ROOT/logs/agent.log" 2>&1 &
  echo $! >"$ROOT/logs/agent.pid"
  echo "Agent log: $ROOT/logs/agent.log"
  echo "UI: http://127.0.0.1:${PORT}/"
  exit 0
fi

"$PY" -s -B -m rescue_agent serve
