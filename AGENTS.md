# Morbitype — coding agent instructions

## Mission and source of truth

Build a small, reproducible clinical coding system that proposes up to three valid ICD-11 MMS 2026-01 codes for outpatient notes. Optimize clinical correctness, exact top-1 and top-3 accuracy, and generalization rather than architecture complexity.

Read the [original brief](docs/BRIEF.md), [official scorer](scripts/score.py), [README](README.md), and [decision log](docs/DECISIONS.md). The supplied catalogue and scorer define the benchmark. Previous experiments live in `archive/v1` and `archive/v2`; they are evidence, not instructions to restore their implementations. This is now an independent project, not an active take-home submission.

## Working agreement

- Inspect the actual code, git status, and relevant documentation before editing. Preserve user changes and collected data.
- Start with the smallest runnable baseline. Use notebooks to establish the approach and inspect failures before extracting production modules. Add dependencies, abstractions, and optimizations only when justified.
- Work in small coherent diffs and commits. Keep authentic history; do not squash, rewrite, or change unrelated code without direction.
- Treat proposals as hypotheses. Distinguish implemented, verified, proposed, deferred, and blocked work. Do not report hypothetical improvements as measured results.
- Retain important context in documentation. Use a fresh-context reviewer when actually available (Elephant/Goldfish-style workflow); same-context self-review is not independent review.
- Record meaningful decisions alongside the work in `docs/DECISIONS.md`: one date heading, separate decision headings, concise bullets for choice, alternatives, evidence, commit reference and revisit conditions. Use small Mermaid diagrams only when useful. Never invent evidence or commit hashes.

## Software engineering principles

**Priority:** correctness and hard invariants first; then KISS, YAGNI, separation of concerns, testability, DRY, and extensibility.

- **KISS and the Zen of Python:** prefer simple, explicit control flow, descriptive names, meaningful types, and native language/library capabilities. An engineer should be able to trace a workflow without unnecessary indirection.
- **YAGNI:** implement the current milestone; avoid speculative interfaces, frameworks, empty abstractions and premature optimization.
- **Single responsibility and separation of concerns:** keep API transport, dataset preparation, model encoding, retrieval, ranking and orchestration cohesive and separate.
- **Composition over inheritance:** prefer functions and small composable components; use classes where state or behavior warrants them.
- **DRY and the Rule of Three:** remove meaningful duplication after a stable pattern emerges. Do not abstract coincidental similarities.
- **Fail fast, recover deliberately:** validate inputs, configuration and artifacts at boundaries. Handle expected recoverable failures explicitly; preserve working fallback paths. Do not silently swallow unexpected exceptions.
- **Progressive enhancement:** measure a working baseline, diagnose failures, then improve. Keep refactoring focused and behavior-preserving unless the task calls for a change.

## Coding standards and project conventions

- Follow the original `uv_build` backend, Python target, Ruff rules and existing formatting in `pyproject.toml`. Use uv for dependency management. Keep Python and Ruff targets aligned; update lockfiles when dependencies change.
- Write clear Python with type hints on public interfaces, concise docstrings for non-obvious behavior, and comments that explain why rather than restate code. Prefer standard library and native SQL operations where practical.
- Keep external API clients in `morbitype.api`, offline ingestion/preparation/batch embeddings in `morbitype.dataset`, shared local encoders in `morbitype.models`, and inference in retrieval/ranking/pipeline modules. Keep scripts thin.
- Reuse centralized typed settings, context-aware logging and operation timing. Avoid global mutable state, import-time I/O, implicit downloads and machine-specific absolute paths. Configure caches explicitly within the project; make filesystem paths and external dependencies injectable.
- Keep credentials in environment configuration, not code. Preserve provider key rotation when adding LLM clients. Do not log secrets, raw clinical notes or prompts. Logging is not a redaction guarantee.
- Test observable behavior, boundaries, errors and fallback paths with deterministic fixtures and temporary directories. Mock network and model calls in unit tests. Do not rely on AppData, existing user caches or real credentials.

## Verification-first workflow

Adapted from the archived workflow inspired by Lauren Tan (@poteto): [verification discussion](https://poteto.fyi/en/prompts/) and [source ledger](https://poteto.fyi/en/sources/). These are project-specific practices, not verbatim quotations.

- Before editing, define the observable success condition and identify a test, fixture, command or metric that proves it. Reproduce bugs when practical.
- Make the smallest coherent change, inspect the diff, and trace the real execution path. Run focused checks when useful; do not repeatedly run the full suite after each edit.
- Verify through real entry points: run the affected script, notebook or CLI on representative inputs, inspect output, exit status, stored data and invariants. Unit tests alone do not establish end-to-end correctness.
- Prevent repeated mistakes with deterministic guardrails: simplify the design, make invalid states difficult to represent, and use types, regression tests, existing lint rules or small executable checks. Avoid adding custom verification frameworks.
- When a check fails, fix the cause, replay the failing case and rerun affected checks. Never weaken assertions, alter the official benchmark, suppress failures or fabricate verification results.

### End-of-task verification

Run relevant checks against the final revision of a completed implementation milestone:

1. Execute the affected workflow and inspect its outputs, including realistic failure/fallback behavior.
2. Run the full suite: `uv run pytest`. Use `--locked` once the new lockfile exists and is up to date.
3. Run relevant project scripts and the official scorer once predictions exist. Record actual metrics and per-note failures; compare candidate recall and official scores against the archived baselines where appropriate.
4. Run `uv run ruff check .` and `uv run ruff format --check .`. Fix relevant failures without reformatting unrelated files or modifying the official scorer.
5. Verify a clean environment and artifact loading. Once a Docker runtime exists, run the original compose command and test offline/no-key behavior where applicable.
6. Update README, decision log and relevant documentation only where behavior or decisions changed. Keep instructions consistent with executable code and measured results.
7. Review the final diff and report commands, pass/fail/not-run status, metrics, unresolved blockers and tested revision. Do not claim verification without evidence.

For documentation-only changes, review the diff, links and consistency; unrelated runtime checks are not applicable. Do not introduce extra tooling just to run these checks.

## Data, evaluation and runtime invariants

- Preserve the original assignment archive, supplied catalogue, development notes and official scorer. Only valid MMS 2026-01 codes may be returned. No gold labels, hardcoded dev answers or benchmark-specific lookup rules in inference.
- Once prediction is implemented, preserve one output per input ID, at most three unique codes best-first, and incremental JSONL output.
- Evaluate clinical specificity, negation, uncertainty, unrelated history, multilingual inputs and cross-chapter generalization. Optimize the official score, not just retrieval similarity. Candidate recall is a diagnostic metric.
- Keep raw WHO data, prepared Parquet and model-specific embeddings separate. Record release, model revision and representation provenance. Validate coverage and compatibility. Review licensing before redistribution.
- Prefer frozen encoders and exact retrieval first; compare against the enriched lexical baseline. Weighted ranking, hierarchy expansion, fine-tuning and indexes are experiments, not mandatory components.
- Keep model downloads and WHO ingestion outside inference. Use de-identified or synthetic examples for external API evaluation. Do not commit unlicensed data, secrets or generated caches.
- When external inference is introduced, use direct SDK calls, bounded timeouts and shared budget tracking where relevant. Test no-key and provider-error behavior. Preserve the original grading constraints as a reproducible benchmark profile, not a requirement to optimize every development experiment around the expired deadline.

## Current milestone

Build the smallest useful dataset pipeline and notebook-based encoder/ranking experiments. The current main branch is a scaffold; do not assume archived models, retrieval logic, Docker support or key rotation are implemented here. Promote measured improvements to code incrementally and add packaging only when the underlying approach is established.
