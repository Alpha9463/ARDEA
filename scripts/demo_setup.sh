#!/usr/bin/env bash
# ARDEA demo-day bootstrap — one command from a cold machine to demo-ready.
#
#   bash scripts/demo_setup.sh            # install + verify everything, print status
#   bash scripts/demo_setup.sh --serve    # ...then launch the website (API + UI)
#
# Idempotent: every step checks before installing, so re-running is a fast
# PRE-FLIGHT CHECK on demo day. Installs/verifies, in order:
#   1. Homebrew deps  — uv, tesseract (OCR), node (UI), ollama
#   2. Python venv    — .venv with the demo extras (mirrors run.sh)
#   3. Ollama         — server running + qwen2.5:7b-instruct pulled (OSS swap demo)
#   4. Docker         — Docker Desktop running
#   5. SearXNG        — metasearch container up + JSON API answering (live crawl)
#   6. Chromium       — Playwright browser for the live crawl
#   7. Engine smoke   — offline SG P6 run must produce rows (zero keys)
#   8. Website        — with --serve, hands off to ./run.sh (FastAPI + Vite UI)
#
# macOS-first (the demo machine); on Linux install docker/ollama with your
# package manager first and re-run — steps that are already satisfied no-op.
set -uo pipefail

cd "$(cd "$(dirname "$0")/.." && pwd)"

GREEN=$'\033[32m'; RED=$'\033[31m'; YELLOW=$'\033[33m'; BOLD=$'\033[1m'; RESET=$'\033[0m'
declare -a SUMMARY=()
ok()   { echo "${GREEN}✓${RESET} $1"; SUMMARY+=("${GREEN}✓${RESET} $1"); }
warn() { echo "${YELLOW}!${RESET} $1"; SUMMARY+=("${YELLOW}!${RESET} $1"); }
die()  { echo "${RED}✗${RESET} $1"; SUMMARY+=("${RED}✗${RESET} $1"); FAILED=1; }
FAILED=0

# Leaked ARDEA_* variables in the calling shell silently redirect every command
# below (e.g. an exported ARDEA_LLM from an earlier experiment) — surface them.
LEAKED=$(env | grep -E "^ARDEA_[A-Z_]*=" || true)
if [ -n "$LEAKED" ]; then
  warn "ARDEA_* variables are set in this shell and will steer every run:"
  echo "$LEAKED" | sed 's/^/      /'
  echo "      unset them for the stock demo: unset \$(env | grep -oE '^ARDEA_[A-Z_]*' | tr '\n' ' ')"
fi

# ---------- 1. Homebrew + base tools ----------
if [[ "$(uname)" == "Darwin" ]] && ! command -v brew >/dev/null; then
  die "Homebrew missing — install from https://brew.sh then re-run"
  exit 1
fi
brew_install() { # brew_install <cmd-to-check> <formula> [--cask]
  local cmd="$1" formula="$2" kind="${3:-}"
  if command -v "$cmd" >/dev/null; then ok "$formula present"; return 0; fi
  echo "installing $formula ..."
  if brew install $kind "$formula" >/dev/null 2>&1; then ok "$formula installed"; else die "$formula install failed"; fi
}
if [[ "$(uname)" == "Darwin" ]]; then
  brew_install uv uv
  brew_install tesseract tesseract
  brew_install node node
  brew_install ollama ollama
else
  for c in uv tesseract node ollama docker; do
    command -v "$c" >/dev/null && ok "$c present" || warn "$c missing — install via your package manager"
  done
fi

# ---------- 2. Python venv (delegates the tricky parts to run.sh conventions) ----------
if [ ! -x .venv/bin/python ]; then
  echo "creating .venv ..."
  uv venv .venv >/dev/null 2>&1 || python3 -m venv .venv
fi
if .venv/bin/python -c "import ardea" >/dev/null 2>&1; then
  ok "venv ready (ardea importable)"
else
  echo "installing project deps (api,extract,ocr,eval,crawl) ..."
  if uv pip install --python .venv/bin/python -e ".[api,extract,ocr,eval,crawl]" >/dev/null 2>&1; then
    ok "venv deps installed"
  else
    die "venv install failed — try: uv pip install --python .venv/bin/python -e '.[api,extract,ocr,eval,crawl]'"
  fi
fi
# gemini extra is best-effort: its google-genai pin conflicts under a strict
# resolver (deliberately deferred); the live-mapper demo needs it + GEMINI_API_KEY.
.venv/bin/python -c "import google.genai" >/dev/null 2>&1 \
  && ok "gemini extra present (live AI mapper available)" \
  || warn "gemini extra absent — live AI mapper unavailable (offline stub + ollama still work)"

# ---------- 3. Ollama: server + the open-weights model ----------
if command -v ollama >/dev/null; then
  if ! pgrep -x ollama >/dev/null; then
    echo "starting ollama serve ..."
    nohup ollama serve >/tmp/ardea-ollama.log 2>&1 &
    sleep 2
  fi
  if curl -sf http://localhost:11434/api/tags >/dev/null 2>&1; then
    ok "ollama serving on :11434"
    if ollama list 2>/dev/null | grep -q "qwen2.5:7b-instruct"; then
      ok "qwen2.5:7b-instruct pulled (OSS swap: ARDEA_LLM=ollama)"
    else
      echo "pulling qwen2.5:7b-instruct (~4.7 GB, one-time) ..."
      ollama pull qwen2.5:7b-instruct && ok "qwen2.5:7b-instruct pulled" || die "model pull failed"
    fi
  else
    die "ollama installed but not answering on :11434 (see /tmp/ardea-ollama.log)"
  fi
fi

# ---------- 4. Docker daemon ----------
if ! docker info >/dev/null 2>&1; then
  if [[ "$(uname)" == "Darwin" ]]; then
    [ -d "/Applications/Docker.app" ] || brew install --cask docker >/dev/null 2>&1
    echo "starting Docker Desktop (waiting for the daemon) ..."
    open -a Docker
    for _ in $(seq 1 60); do docker info >/dev/null 2>&1 && break; sleep 3; done
  fi
fi
docker info >/dev/null 2>&1 && ok "docker daemon up" || die "docker daemon not available"

# ---------- 5. SearXNG (live-crawl discovery) ----------
if docker info >/dev/null 2>&1; then
  docker compose -f infra/docker-compose.yml up -d searxng >/dev/null 2>&1
  for _ in $(seq 1 20); do
    curl -sf "http://localhost:8888/search?q=ping&format=json" >/dev/null 2>&1 && break; sleep 2
  done
  curl -sf "http://localhost:8888/search?q=ping&format=json" >/dev/null 2>&1 \
    && ok "searxng JSON API on :8888" || die "searxng not answering on :8888"
fi

# ---------- 6. Playwright Chromium (live crawl rendering) ----------
.venv/bin/python -c "import playwright" >/dev/null 2>&1 \
  || uv pip install --python .venv/bin/python playwright >/dev/null 2>&1
if .venv/bin/python - <<'PY' >/dev/null 2>&1
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    p.chromium.launch().close()
PY
then
  ok "playwright chromium ready"
else
  echo "installing chromium ..."
  .venv/bin/python -m playwright install chromium >/dev/null 2>&1 \
    && ok "playwright chromium installed" || die "chromium install failed"
fi

# ---------- 7. Engine smoke: the zero-key offline run must produce rows ----------
# Force the offline profile explicitly: an ARDEA_* variable exported in the
# calling shell (a leftover from experimenting with the live commands) must not
# redirect the smoke to a live backend — and if it fails anyway, SHOW the output.
SMOKE_OUT=$(env ARDEA_LLM=stub ARDEA_CRAWLER=fixture ARDEA_SEARCH=seed ARDEA_LLM_FALLBACK= \
  .venv/bin/python run.py --country SG --pillar 6 --out /tmp/ardea-demo-smoke 2>&1)
if echo "$SMOKE_OUT" | grep -q "rows="; then
  ok "engine smoke: offline SG P6 produced rows (zero keys, deterministic)"
else
  echo "$SMOKE_OUT" | tail -6
  die "engine smoke failed — see the output above"
fi

# ---------- 8. Live-mapper key check (informational) ----------
grep -qs "^GEMINI_API_KEY=." .env && ok "GEMINI_API_KEY present in .env (live AI runs ready)" \
  || warn "no GEMINI_API_KEY in .env — live AI mapper will be unavailable (stub + ollama fine)"

echo
echo "${BOLD}── demo readiness ─────────────────────────────────────${RESET}"
for line in "${SUMMARY[@]}"; do echo "  $line"; done
echo "${BOLD}───────────────────────────────────────────────────────${RESET}"
echo "  offline demo : .venv/bin/python run.py --country SG --pillar 6"
echo "  OSS swap     : ARDEA_LLM=ollama .venv/bin/python run.py --country SG --pillar 6"
echo "  live crawl   : ARDEA_CRAWLER=playwright ARDEA_SEARCH=searxng SEARXNG_URL=http://localhost:8888 \\"
echo "                 ARDEA_LLM=gemini ARDEA_LLM_MODEL=gemini-2.5-flash .venv/bin/python scripts/live_smoke.py --countries SG --pillar 6"
echo "  website      : ./run.sh   (FastAPI :8000 + UI http://localhost:5173)"
echo

if [ "$FAILED" -ne 0 ]; then exit 1; fi
if [[ "${1:-}" == "--serve" ]]; then
  echo "launching the website (./run.sh) ..."
  exec ./run.sh
fi
