# Morbitype — coding agent instructions

## Working agreement

- Read [README](README.md), [package layout](src/morbitype/README.md), [benchmark](docs/BRIEF.md) and [decisions](docs/DECISIONS.md). Inspect git status and the actual code before editing; preserve user changes and historical branches.
- Start with the smallest runnable experiment, measure failures, then expand. Keep changes focused and dependencies justified. Archive results are evidence, not the current implementation.
- Record meaningful choices, alternatives, evidence and revisit conditions in DECISIONS.md, grouped by date. Keep authentic commits; distinguish plans from verified results.

## Engineering standards

- **Correctness, KISS, YAGNI and Zen of Python:** explicit control flow, descriptive names, public type hints and useful docstrings; no speculative abstractions or premature optimization.
- **Separation of concerns and single responsibility:** follow package boundaries; keep scripts thin and reuse shared settings, logging and operation timing.
- **Composition over inheritance; DRY and Rule of Three:** prefer simple functions and extract abstractions when reuse is established.
- **Fail fast and progressive enhancement:** validate boundaries, handle expected errors explicitly and improve measured baselines without breaking existing behavior.
- Preserve uv_build, Python and Ruff settings; use uv and regenerate the lockfile when dependencies change.
- No import-time filesystem writes, implicit downloads, machine-specific paths or secrets in code/logs. Use explicit project-local caches and injectable dependencies. Never log raw clinical text or prompts; use synthetic/de-identified examples for external API tests.

## Verification

Inspired by [Lauren Tan's verification-first workflow](https://poteto.fyi/en/prompts/).

- Define observable success before editing; reproduce bugs when practical. Use focused checks during development and reserve full verification for the completed milestone.
- Review the execution path and diff; use a fresh-context reviewer when available. Self-review is not independent review.
- Prevent recurring failures with types, deterministic fixtures, regression tests and existing lint rules. Mock external calls in unit tests and use temporary directories. Fix causes rather than weaken assertions or hide errors.

At the end of implementation:

1. Run affected scripts/notebooks/CLI and inspect outputs, failure paths and invariants.
2. Run `uv run pytest`, the relevant evaluation scripts and official scorer when applicable.
3. Run `uv run ruff check .` and `uv run ruff format --check .`; use `--locked` for uv commands once the lockfile exists. Do not modify the supplied scorer just to pass lint.
4. Check clean-environment execution and offline/no-key behavior when implemented.
5. Update affected documentation, inspect final diff, and report actual metrics, tested revision, pass/fail/not-run checks and blockers.

For documentation-only changes, check content, links and diff instead of running unrelated tests.

## Project invariants

- Preserve supplied data, original archive and scorer. Predict up to three unique valid MMS 2026-01 codes, best first, one JSONL output per input ID; no gold labels or hardcoded benchmark answers in inference.
- Measure top-1/top-3, candidate recall and generalization across specificity, negation, uncertainty, languages and chapters.
- Keep raw data, prepared catalogue and embeddings separate; record source/model/representation versions and respect licensing.
- Start with frozen encoders and exact retrieval; choose ranking, indexes or fine-tuning based on evidence. Keep ingestion/model downloads outside inference.
- When adding LLM clients, preserve key rotation, bounded requests and local fallback. Original runtime constraints are a reproducible benchmark profile, not mandatory for every experiment.
