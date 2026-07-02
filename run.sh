#!/usr/bin/env bash
# ============================================================================
# ARDEA — update + launch the app (FastAPI backend :8000 + Vite UI :5173).
#
#   ./run.sh              update from git, ensure deps, launch both servers
#   ./run.sh --no-update  skip git pull + dependency install, just launch
#   ./run.sh --update     update + install deps, then exit (no launch)
#   ./run.sh --stop       kill anything on :8000 / :5173 and exit
#
# Offline by default (stub LLM + local fixtures) — no network or keys needed.
# Live mode reads GEMINI_API_KEY from .env if present. Ctrl+C stops both servers.
# ============================================================================
set -euo pipefail

# --- config -----------------------------------------------------------------
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV="$ROOT/.venv"
PY="$VENV/bin/python"
API_PORT=8000
UI_PORT=5173
# Extras the running app needs: API surface, HTML/PDF extraction, OCR (SG
# scanned slice), gold recall, live Playwright crawl. `gemini` is handled
# separately (best-effort) because google-genai's declared pydantic floor
# conflicts with our pin under a strict resolver, though the build runs fine.
EXTRAS="api,extract,ocr,eval,crawl"
LOG_DIR="$ROOT/.dev-logs"

cd "$ROOT"
DO_UPDATE=1; LAUNCH=1
case "${1:-}" in
  --no-update) DO_UPDATE=0 ;;
  --update)    LAUNCH=0 ;;
  --stop)      DO_UPDATE=0; LAUNCH=0; STOP_ONLY=1 ;;
  "")          ;;
  *) echo "unknown flag: $1"; exit 2 ;;
esac

info() { printf '\033[1;36m▸ %s\033[0m\n' "$*"; }
warn() { printf '\033[1;33m! %s\033[0m\n' "$*"; }

# Install into the venv, tolerating a uv-created venv (no pip) or a stdlib venv.
# Prefers uv when available (fast, and matches how such a venv was made); else
# bootstraps pip with ensurepip and uses that.
py_install() {  # args after `install`, e.g.  py_install -e ".[api]"
  if command -v uv >/dev/null 2>&1; then
    uv pip install --python "$PY" "$@"
  else
    if ! "$PY" -m pip --version >/dev/null 2>&1; then
      info "bootstrapping pip (ensurepip)"
      "$PY" -m ensurepip --upgrade >/dev/null 2>&1 \
        || { warn "this venv has no pip and uv is not installed — install uv (https://astral.sh/uv) or recreate .venv with pip"; return 1; }
    fi
    "$PY" -m pip install "$@"
  fi
}

free_port() {  # kill whatever is listening on $1 (ignore if nothing is)
  local pids; pids="$(lsof -ti "tcp:$1" 2>/dev/null || true)"
  if [ -n "$pids" ]; then
    info "freeing port $1"
    echo "$pids" | xargs kill -9 2>/dev/null || true
  fi
  return 0  # never non-zero: a bare call under `set -e` must not abort the script
}

# --- --stop shortcut --------------------------------------------------------
if [ "${STOP_ONLY:-0}" = 1 ]; then
  free_port "$API_PORT"; free_port "$UI_PORT"
  info "stopped."; exit 0
fi

# --- update -----------------------------------------------------------------
if [ "$DO_UPDATE" = 1 ]; then
  if git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    branch="$(git rev-parse --abbrev-ref HEAD)"
    if [ -z "$(git status --porcelain --untracked-files=no)" ]; then
      info "git pull (fast-forward $branch)"
      git pull --ff-only 2>&1 | sed 's/^/    /' || warn "git pull skipped (no upstream / not ff)"
    else
      warn "working tree has uncommitted changes — skipping git pull"
    fi
  fi

  if [ ! -x "$PY" ]; then
    info "creating virtualenv (.venv)"
    python3 -m venv "$VENV"
  fi
  info "installing Python deps  (.[$EXTRAS])"
  py_install --quiet -e ".[$EXTRAS]" || { warn "dependency install failed"; exit 1; }

  # Live Gemini (best-effort): its metadata pins pydantic>=2.12.5 vs our 2.9.2,
  # so a strict resolver refuses it — but the installed build works at runtime.
  # Only (re)install if the module is missing; offline mode never needs it.
  if "$PY" -c "import google.genai" 2>/dev/null; then
    info "google-genai present (live Gemini available)"
  else
    py_install --quiet -e ".[gemini]" 2>/dev/null \
      && info "google-genai installed" \
      || warn "google-genai not installed (offline works; for live Gemini: uv pip install --python .venv/bin/python google-genai==2.9.0)"
  fi

  # Playwright Chromium (live crawl only) — best-effort, offline still works.
  "$PY" -m playwright install chromium >/dev/null 2>&1 \
    && info "playwright chromium ready" \
    || warn "playwright chromium not installed (live crawl unavailable; offline OK)"

  info "installing UI deps (npm)"
  ( cd "$ROOT/ui" && npm install --silent )
else
  [ -x "$PY" ] || { echo "no .venv — run without --no-update first"; exit 1; }
fi

[ "$LAUNCH" = 1 ] || { info "update complete."; exit 0; }

# --- launch -----------------------------------------------------------------
mkdir -p "$LOG_DIR"
free_port "$API_PORT"; free_port "$UI_PORT"

# Load .env (GEMINI_API_KEY etc.) so live mode works; harmless offline.
if [ -f "$ROOT/.env" ]; then set -a; . "$ROOT/.env"; set +a; info "loaded .env"; fi

API_PID=""; UI_PID=""
cleanup() {
  info "stopping servers…"
  [ -n "$UI_PID" ]  && kill "$UI_PID"  2>/dev/null || true
  [ -n "$API_PID" ] && kill "$API_PID" 2>/dev/null || true
  free_port "$API_PORT"; free_port "$UI_PORT"
  exit 0
}
trap cleanup INT TERM

info "starting backend  → http://127.0.0.1:$API_PORT  (log: .dev-logs/api.log)"
( cd "$ROOT" && "$VENV/bin/uvicorn" ardea.api.app:app --host 127.0.0.1 --port "$API_PORT" ) \
  >"$LOG_DIR/api.log" 2>&1 &
API_PID=$!

info "starting frontend → http://localhost:$UI_PORT  (log: .dev-logs/ui.log)"
( cd "$ROOT/ui" && npm run dev ) >"$LOG_DIR/ui.log" 2>&1 &
UI_PID=$!

# --- health check -----------------------------------------------------------
wait_up() {  # $1=name $2=url
  for _ in $(seq 1 40); do
    curl -sf -o /dev/null "$2" && { info "$1 is up"; return 0; }
    sleep 0.5
  done
  warn "$1 did not come up — check its log"; return 1
}
wait_up "backend"  "http://127.0.0.1:$API_PORT/api/config" || { tail -20 "$LOG_DIR/api.log"; cleanup; }
wait_up "frontend" "http://localhost:$UI_PORT/"            || { tail -20 "$LOG_DIR/ui.log";  cleanup; }

printf '\n\033[1;32m✓ ARDEA is running\033[0m\n'
printf '   UI:      http://localhost:%s\n' "$UI_PORT"
printf '   API:     http://127.0.0.1:%s/api/config\n' "$API_PORT"
printf '   Logs:    .dev-logs/{api,ui}.log\n'
printf '   Stop:    Ctrl+C  (or ./run.sh --stop)\n\n'

# Keep the script in the foreground; Ctrl+C triggers cleanup of both children.
wait
