# ARDEA developer workflow.
# `uv` is the package manager (https://docs.astral.sh/uv/). Falls back to python -m
# where reasonable so the targets work even without uv installed.

UV ?= uv
PY ?= python
COUNTRY ?= SG
PILLAR ?= 6

.DEFAULT_GOAL := help

.PHONY: help
help: ## Show this help
	@grep -E '^[a-zA-Z0-9_-]+:.*?## .*$$' $(MAKEFILE_LIST) \
		| awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2}'

.PHONY: setup
setup: ## Create the venv and install dev + light runtime deps
	$(UV) venv
	$(UV) pip install -e ".[dev,extract,eval,llm]"

.PHONY: setup-all
setup-all: ## Install ALL extras (heavy: ocr, crawl, oss, store, graph, api)
	$(UV) pip install -e ".[dev,all]"
	$(UV) run playwright install chromium || true

.PHONY: lint
lint: ## Lint with ruff
	$(UV) run ruff check src tests eval

.PHONY: format
format: ## Auto-format with ruff
	$(UV) run ruff format src tests eval
	$(UV) run ruff check --fix src tests eval

.PHONY: fmt-check
fmt-check: ## Verify formatting without changing files
	$(UV) run ruff format --check src tests eval

.PHONY: typecheck
typecheck: ## Static type check with mypy
	$(UV) run mypy src

.PHONY: test
test: ## Run unit + integration tests (offline) with coverage
	$(UV) run pytest --cov=ardea --cov-report=term-missing -m "not live"

.PHONY: test-int
test-int: ## Run only integration tests
	$(UV) run pytest -m integration

.PHONY: eval
eval: ## Score outputs against the Round 1 ground-truth database (SG default)
	$(UV) run python -m eval.run

.PHONY: eval-all
eval-all: ## Score ALL 10 economies x both pillars vs the Round 1 + Round 2 databases
	$(UV) run python -m eval.run --countries SG,AU,MY,TH,CN,IN,ID,RU,LA,MN --pillars 6,7

.PHONY: package
package: ## Regenerate submission/outputs — every economy x pillar, schema-checked
	@[ -d Database ] || echo "WARNING: Database/ (untracked organiser materials) is absent — regenerated outputs will silently LACK baseline discrepancies and inventory Law-Number/Last-Amended backfill. Regenerate from a checkout that has it."
	@set -e; for cc in SG AU MY TH CN IN ID RU LA MN TL; do \
	  for p in 6 7; do \
	    extra=""; [ "$$cc" = "TL" ] && extra="--allow-empty"; \
	    .venv/bin/python run.py --country $$cc --pillar $$p --out submission/outputs; \
	    .venv/bin/python -m eval.assert_schema $$extra submission/outputs/$${cc}_P$${p}/$${cc}_P$${p}.csv; \
	  done; \
	done

.PHONY: run
run: ## Run the pipeline (e.g. make run COUNTRY=SG PILLAR=6)
	$(UV) run python run.py --country $(COUNTRY) --pillar $(PILLAR)

.PHONY: api
api: ## Serve the Audit UI backend (FastAPI)
	$(UV) run uvicorn ardea.api.app:app --reload --port 8000

.PHONY: up
up: ## Start infra (searxng, api, ui) via docker compose — profiles: store, graph, oss
	docker compose -f infra/docker-compose.yml up -d

.PHONY: down
down: ## Stop infra
	docker compose -f infra/docker-compose.yml down

.PHONY: ui
ui: ## Run the React audit UI dev server
	cd ui && npm install && npm run dev

.PHONY: ui-build
ui-build: ## Build the React audit UI
	cd ui && npm install && npm run build

.PHONY: ci
ci: lint fmt-check typecheck test ## Run the full local CI gate

.PHONY: clean
clean: ## Remove caches and build artifacts
	rm -rf .pytest_cache .mypy_cache .ruff_cache .coverage htmlcov dist build *.egg-info
	find . -type d -name __pycache__ -prune -exec rm -rf {} +
