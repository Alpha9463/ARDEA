# Summary

<!-- What changed and why. Link the relevant plan section / ADR. -->

## Type
- [ ] feat  - [ ] fix  - [ ] docs  - [ ] refactor  - [ ] test  - [ ] chore

## Checklist
- [ ] `make ci` is green (ruff + format + mypy + pytest)
- [ ] Offline default profile still runs (`python run.py --country SG --pillar 6`)
- [ ] New external deps are behind a port + imported lazily
- [ ] Versions pinned (no `latest`)
- [ ] Citation invariant preserved (no unverifiable excerpt can be exported)
- [ ] ADR added/updated if this is an architectural decision
- [ ] Docs/README updated if behaviour or commands changed

## Rubric impact
<!-- Which scored area does this move: Substantive Accuracy / Technical Resilience / Architecture? -->
