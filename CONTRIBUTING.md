# Contributing to ARDEA

## Getting started

```bash
make setup          # venv + dev deps
pre-commit install  # run the gate on every commit
make ci             # ruff + format-check + mypy + pytest
```

## Ground rules

- **Hexagonal discipline.** The domain core (`src/ardea/domain`) imports no
  adapters and does no I/O. New external dependencies go behind a **port** in
  `src/ardea/ports` with an adapter in `src/ardea/adapters`, and are imported
  **lazily** inside the adapter (keep `import ardea` light).
- **Offline-safe defaults.** Anything on the default profile must run with no
  network/API keys. Heavy/live behaviour lives behind a non-default profile.
- **Pin versions.** No `latest` — a hackathon README requirement. Pin in
  `pyproject.toml` (Python) and `ui/package.json` (UI).
- **Type everything.** `mypy --strict` must pass (`make typecheck`).
- **Tests first for behaviour.** Domain logic gets unit tests; pipeline changes
  get/keep the offline slice green. Mark service-touching tests `@pytest.mark.live`.
- **Citation invariant is sacred.** Never weaken `domain/verification.py` such
  that an unverifiable excerpt could be exported.

## Commits & PRs

- **Conventional Commits** (`feat:`, `fix:`, `docs:`, `refactor:`, `test:`…).
- Branch off `main`; open a PR using the template; CI must be green.
- Record notable architectural decisions as a new ADR in `docs/adr/`.

## Adding an adapter

1. Implement the relevant `Protocol` from `src/ardea/ports`.
2. Wire it in `container.py` behind its `ARDEA_*` setting.
3. Add a profile entry to `configs/models.yaml` if it's an LLM/embedder.
4. Add a unit test; keep heavy imports lazy.
