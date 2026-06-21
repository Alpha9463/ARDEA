## ARDEA vs RDTII 2.1 — Grounded Gap Analysis & Improvement Plan

Scope verified against source: `domain/models.py` (`OUTPUT_COLUMNS`, `OutputRow`), `pipeline/nodes.py` (`build_mapping_prompt` payload, `_route`), `pipeline/runner.py` (`_row`, dedup key), `pipeline/export.py` (default outputs), `domain/scoring.py` (Zone-3 heuristic, not wired), `domain/indicators.py` + `configs/indicators.yaml` (taxonomy, `scope_notes`, `scoring`, `precedence_rule`), and `llm_contract.py` (`LlmProvision` schema, `MAPPING_SYSTEM`).

A structural caveat first: ARDEA's `OUTPUT_COLUMNS` is locked to the **hackathon Output_Template** field set (Economy, Law Name, Law Number, Last Amended, Indicator ID, Article/Section, Discovery Tag, Location Reference, Verbatim Snippet, Mapping Rationale, Source URL, Confidence, Notes). The **internal-guide / methodology** field set (Provision text, Act/Law number(s), Pillar, Indicator, Rationale/Impact, **Coverage horizontal/sectoral**, **Timeframe & last amendment**, Address, **URL(s) — multiple**, **Confidence/Relevance + Known/Unknown**, **Flag-for-review**) is a richer superset. The two are reconcilable, but several methodology-mandated fields have no column today.

---

### (1) Field-by-field gap table

| Required RDTII field (rule source) | Present in ARDEA? | Gap |
|---|---|---|
| **Economy** (both reviewers) | Yes — `OutputRow.economy` from `document.country` | None |
| **Law Name** (Policy) | Yes — `law_name` from `document.title` | Title may be a page `<title>`, not the official statute name + year; no normalisation. |
| **Law Number / Ref** (Policy, optional) | Partial — `law_number` from extractor metadata | "may be blank; no validation"; methodology says one provision may rest on **multiple instruments** (Act + Enforcement Decree/Rule) — single string only. |
| **Last Amended** (Policy, **required**) | Partial — `last_amended` from extractor metadata, often blank | Guide rule: must reflect in-force date **and** most recent amendment, use the **latest consolidated version** (worked example flags a wrong revised edition). No in-force/amendment validation; no date parsing; foreign-calendar (Thai B.E. 2562 = 2019) not handled. |
| **Indicator ID** (both, **required**) | Yes — `indicator_id` (P6-I*/P7-I*) | Mapping is to **pillar-set** codes; the guide demands **indicator-level** precision incl. sub-features (6.1 *ban* vs *local-processing*). LLM gets only name+definition+keywords, not `scope_notes`/`scoring` → mis-scoping risk (Banking-Act-confidentiality-as-localisation, MAS-notice-as-horizontal). |
| **Article / Section** (Policy, **required**) | Yes — `article_section` from `chunk.article_ref` | Granularity depends on chunker; guide demands exact paragraph (e.g. `26(2)` not `26`). Not validated against an article/section regex. |
| **Discovery Tag** NEW/KNOWN (both, **required**) | Yes — `discovery_tag` via `KnownProvisionIndex.classify` | KNOWN keyed on title + article_ref match against sample-kit; not reconciled against the **Round 1 Database** (the ground-truth of already-surveyed provisions). A provision in the DB but not the sample kit would be mistagged NEW. |
| **Location Ref** (optional) | Yes — `_location_reference`: `page N` (PDF) / `path#anchor` (HTML) | Strong. Degrades gracefully to `path · Section N`; no fabricated anchors. |
| **Verbatim Snippet** (Policy, **required**) | Yes — `verbatim_snippet`, `verify_excerpt` proves it exists in source | Strongest area; deterministic anti-hallucination gate, paraphrase rejected. Fully meets the audit-trail rule. |
| **Mapping Rationale** ≤300 chars (optional) | Yes — `mapping_rationale`, `max_length=300` | Present and capped. Quality not enforced (guide wants the scoring logic stated, not "about data transfers"). |
| **Source URL** (both, **required**) | Yes — `source_url` | **Single** URL only. Methodology repeatedly states URL **may be multiple** (URL1..URL5 in the DB; primary + amendment + treaty page). |
| **Confidence** 0.00–1.00 (Technical, optional) | Yes — raw LLM self-reported `confidence` | "raw model confidence, not calibrated"; methodology separates **Relevance** (in-scope?) from **Confidence** (extraction certainty) — ARDEA conflates into one float. |
| **Notes** (both, optional) | Yes — OCR CER, review status, `discovered_via` | Good. |
| `source_pdf_path` (JSON) | Yes | None. |
| `ocr_quality_cer` (JSON, target <0.05) | Yes — `ocr_quality_cer`; gate downgrades AUTO_ACCEPT if >0.05 | Meets the OCR-quality rule. |
| `processing_time` (JSON) | Yes — `cost.seconds` (run-level, not per-doc) | Per-document timing not captured (template example is per-document). |
| `model_version` pinned (JSON) | Yes — `cost.model_version` | Present; pinning depends on config discipline, not enforced. |
| `provisions[]` with `raw_context` (JSON) | Yes — `raw_context` 160-char window, `reasoning_trace` | Meets HITL hallucination-check rule. |
| **Coverage** (horizontal/sectoral + sector) — **methodology required** | **No** | Load-bearing across 6.1/6.2/6.4/7.1/7.2/7.4 and all of Pillars 8–12 (horizontal=1 vs sectoral=0.5). No field, no detection, not in LLM schema. Biggest single methodology gap. |
| **Rationale/Impact** (score reason) — methodology required | Partial — folded into `mapping_rationale` | No dedicated Impact column; for score-0-by-absence the guide requires stating the reason + citing the general governing law — not produced. |
| **Flag for review** (Yes/No) — methodology required | Partial — encoded as `Notes` status (`queued_for_review`/`conflict_needs_legal_review`) | No first-class boolean; reviewer can't filter on it. Triggers (undefined statutory terms, de-jure/de-facto gap, multi-indicator overlap, gov-data overlap) not detected. |
| **RDTII indicator SCORE** 0/0.5/1 — methodology core | **No (in default output)** | `domain/scoring.py` exists but **not wired into `run_pipeline`**; `weight` in YAML never applied; no economy/pillar aggregation. No score field on `OutputRow`. |

---

### (2) Methodology gaps (beyond the field table)

**a. Coverage classification (horizontal/sectoral).** Guide rule, repeated per pillar: *"a restriction applied HORIZONTALLY scores higher (often 1) than the same restriction applied only SECTORALLY (often 0.5)."* ARDEA has no coverage field, no sector detector (financial/telecom/health/accounting/biometric/genetic/tax keywords), and the `scope_notes` that encode this are not in the mapping prompt. Directly blocks correct scoring of 6.1/6.2/6.4/7.1/7.2/7.4.

**b. Multi-law & multi-URL provisions.** Guide: *"Act/Law Number and URL fields may each hold MULTIPLE values… a single mapped requirement may span Act → Enforcement Decree → Enforcement Rules."* And cross-cutting: *one provision (platform licensing) → indicators 9.4 AND 12.3.* ARDEA emits one row per (provision, indicator) with a single `law_number` and single `source_url`; it cannot represent a provision resting on several instruments, and reference-chasing finds amendments but they aren't joined back onto the parent provision's row.

**c. Relevance vs confidence as separate signals.** Methodology defines **Relevance** = is the measure in RDTII scope (digital-trade-related, non-preferential, enforced, official source, correct indicator scope) and **Confidence** = extraction/mapping certainty. ARDEA carries one `confidence` float. There is no relevance/scope gate that excludes out-of-scope matter (raw materials, e-waste, offline-only, non-commercial services, **government data** for P6) — so a government-data localisation clause would be scored despite the explicit carve-out in 6.1–6.4 / 7.3.

**d. Non-regulatory indicators.** 18 indicators (1.1/1.2/9.2 from WITS/V-Dem; 1.3/2.4/4.4/4.7/4.8/5.6/**6.5**/12.10–12.13 from treaty-status lookups) must **not** be mined from statutes. In scope here only **P6-I5 (6.5)**: ARDEA correctly marks it `source: third_party` and excludes it via `regulatory_for_pillar`, but performs **no TAPED / COE-Treaty-108 / agreement-status lookup**, so 6.5 is simply never populated. The methodology says it should be a registry/status check, not a blank.

**e. Sector detection.** No mechanism to set sector name when sectoral; needed both for the Coverage field and to route mis-scoped sectoral measures (MAS Cyber-Hygiene notice is *sectoral financial*, not the horizontal cybersecurity framework 7.2 asks for — the exact take-home-assignment trap).

**f. Timeframe / last-amendment extraction.** `last_amended` is passive extractor metadata. Guide requires the **most-recent in-force** version, counting only **active/enforced** (not draft/repealed) measures, with foreign-calendar conversion. No in-force check, no amendment chaining, no B.E.→CE conversion.

**g. Flag-for-review semantics.** Methodology wants an explicit Yes/No with defined triggers: undefined statutory terms ("national security", "legitimate authority"), de-jure/de-facto gaps, mixed binding+non-binding legalisation, government-data overlap, threshold edges, multi-indicator overlap. ARDEA only flags via review-routing notes (low confidence / classifier conflict / OCR) — it misses every *legal-ambiguity* trigger the guide names.

**h. Known/Unknown vs the Round 1 DB.** Discovery tag is classified against the sample-kit known-provisions index, not the **RDTII 2.1 Round 1 Database.xlsx** (Singapore/Australia/Malaysia ground truth). The deck's #1 differentiator is *valid* NEW evidence; without DB reconciliation, ARDEA can't (i) reliably distinguish NEW from already-surveyed, nor (ii) reuse prior official-source URLs for surveyed economies as the guide instructs.

**i. No per-indicator consolidation / best-evidence reconciliation.** Dedup is only on `(indicator, article, snippet)`. The methodology's unit is one best-evidence record per indicator per economy (feeding a single 0/0.5/1 score); ARDEA leaves multi-law reconciliation to humans.

---

### (3) Prioritized improvement backlog

Each item: change · files · effort · impact (rubric block it moves: Substantive Accuracy 40% / Technical Resilience 30% / Architecture 30%).

1. **Feed scope_notes + scoring + precedence into the mapping prompt; add Coverage + data-type + sector to the LLM schema.** Extend `LlmProvision` with `coverage` (horizontal/sectoral), `sector`, `data_type` (personal/non-personal), `government_data` (bool); add the fields to `build_mapping_prompt`'s candidate payload and `MAPPING_SYSTEM`. Files: `llm_contract.py`, `nodes.py` (`map_documents` payload). Effort: **M**. Impact: **Substantive Accuracy** — fixes the documented mis-scoping traps (Banking-Act, MAS-notice) and unblocks scoring; the methodology's coverage rule and government-data carve-out become enforceable.

2. **Add a Coverage column + sector to OutputRow/CSV/JSON and a sector detector.** New fields `coverage`, `sector`; sector keyword set (financial/telecom/health/accounting/biometric/genetic/tax). Files: `domain/models.py` (`OutputRow`, `OUTPUT_COLUMNS`), `runner.py` (`_row`), small detector in `domain/`. Effort: **M**. Impact: **Substantive Accuracy** — Coverage is load-bearing for 6.1/6.2/6.4/7.1/7.2/7.4 scoring (horizontal=1 vs sectoral=0.5).

3. **Wire Zone-3 scoring into the runner and apply weights; add a `score` field per row + per-indicator/pillar aggregation in JSON.** Call `score_indicator` over accepted mappings, attach RDTII 0/0.5/1, roll up with `indicators.yaml` `weight`. Files: `runner.py`, `domain/scoring.py`, `export.py`. Effort: **M**. Impact: **Substantive Accuracy + Architecture** — produces the methodology-core indicator score (bonus points) and uses the weights already in config.

4. **Add an in-scope / relevance gate (separate from confidence) that excludes out-of-scope matter and government data.** Pre-mapping or post-mapping filter dropping raw materials, e-waste, offline-only, non-commercial, and (for P6/7.3) government-data clauses; emit a `relevance` signal distinct from `confidence`. Files: new `domain/relevance.py`, `nodes.py`, `models.py`. Effort: **M**. Impact: **Substantive Accuracy** — enforces coverage filters and the government-data exclusion the guide states for 6.1–6.4/7.3.

5. **Make Flag-for-review a first-class boolean with legal-ambiguity triggers.** Add `flag_for_review: bool` + reason; pattern-match undefined terms, mixed legalisation, multi-indicator overlap, government-data overlap, de-minimis/threshold edges. Files: `models.py`, `nodes.py` (`_verify_and_route`), `runner.py`. Effort: **S–M**. Impact: **Substantive Accuracy + Architecture (audit trail)** — gives the policy judge a filterable triage signal as the methodology prescribes.

6. **Support multiple law numbers and multiple Source URLs per provision.** Change `law_number`/`source_url` handling to lists (CSV: `;`-joined; JSON: arrays); join reference-chased amendments/decrees onto the parent provision. Files: `models.py`, `runner.py`, `export.py`, `pipeline/discovery.py`. Effort: **M–L**. Impact: **Substantive Accuracy** — matches the Act→Decree→Rule hierarchy and URL1..URL5 DB schema; supports cross-cutting one-provision-many-indicators.

7. **Reconcile Discovery Tag against the Round 1 Database, not just the sample kit; reuse its URLs.** Load `RDTII 2.1 Round 1 Database.xlsx` as ground truth for KNOWN classification and prior official-source URLs. Files: `config/` loader, `domain/discovery.py` (`KnownProvisionIndex`), `nodes.py`. Effort: **M**. Impact: **Substantive Accuracy** — correct NEW/KNOWN tagging is the #1 deck differentiator; today NEW can be over-claimed.

8. **Last-amended / in-force validation + foreign-calendar handling.** Parse dates, prefer the latest consolidated version, drop draft/repealed, convert B.E.→CE. Files: extractor adapters (`adapters/extract`), `runner.py`. Effort: **M**. Impact: **Substantive Accuracy** — the guide flags wrong revised-edition dates as a named failure; needed before non-English finals.

9. **Implement P6-I5 (6.5) as a treaty/agreement-status lookup.** Registry of canonical sources (TAPED / COE Treaty 108 signatures chart) → binding-commitment yes/no with evidence URL, instead of leaving it blank. Files: new `adapters/` lookup, `nodes.py`/`runner.py` to emit a non-extraction row. Effort: **M**. Impact: **Substantive Accuracy** — completes Pillar 6 coverage; aligns with the non-regulatory-indicator method.

10. **Resolve the taxonomy-profile ambiguity (guide vs template).** Confirm with organizers and pin one profile as default; document in README. Files: `configs/indicators.yaml`, README. Effort: **S**. Impact: **Substantive Accuracy** — choosing the wrong profile silently changes indicator meaning under identical codes.

11. **Calibrate / split Confidence vs Relevance in the output.** Keep raw model confidence, add a separate relevance/in-scope signal (from item 4); document the distinction. Files: `models.py`, `runner.py`. Effort: **S**. Impact: **Technical Resilience** — gives the technical judge two interpretable signals as the methodology defines.

12. **Per-document `processing_time` in JSON.** Capture per-doc timing alongside run-level. Files: `runner.py`, `models.py`. Effort: **S**. Impact: **Technical Resilience** — matches the template's per-document field.