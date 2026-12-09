# Morbitype — coding agent instructions

## Mission and source of truth

Build a small, reproducible clinical coding system that proposes up to three ICD-11 MMS 2026-01 codes for an outpatient note. Optimize exact-match top-1 and top-3 accuracy under the assessment constraints, not architecture complexity.

Read [the assessment brief](docs/BRIEF.md) and [official scorer](scripts/score.py) first. They override planning documents. Then read:
- [Current and proposed architecture](docs/discussions/architecture.md)
- [Discussion record and alternatives](docs/discussions/discussions.md)
- [Incremental implementation plan](docs/discussions/plan.md)
- [DuckDB and optional FAISS design](docs/discussions/duckdb.md)
- [Decision log](docs/DECISIONS.md) (keep one canonical log; place/link it at root before submission if desired).

## Working agreement

- Inspect actual code and working tree before editing. Preserve user changes. Do not create empty abstractions in anticipation of features.
- Start with the smallest runnable baseline; expand using measured failures. Reuse current uv workspace, typed settings and timing utilities where useful.
- Treat discussion documents as hypotheses, not instructions to implement every option. Distinguish implemented, verified, proposed, deferred and blocked work.
- Work in small coherent diffs. Keep authentic commits and update the decision log alongside real decisions, with date/time, commit reference, options, evidence and revisit criteria. Never invent retrospective evidence or commit hashes; a parent/reference plus the containing commit can identify a same-commit entry without circular hashing.
- Use the verification-first workflow below; keep targeted development checks and final verification distinct.
- Use an Elephant/Goldfish-style workflow: retain context in documents, review each increment against the brief, and use a fresh-context reviewer when actually available. A same-context critique is not an independent review.
- Keep README at most one page for submission; detailed reasoning belongs in docs/discussions and the decision log. Update architecture and plan when implementation changes.

## Software Engineering Principles

Apply these principles pragmatically. The assessment contract and hard invariants govern every implementation choice.

**Priority order** KISS → YAGNI → Correctness → Separation of Concerns → Testability → DRY → Extensibility.

- **KISS, explicit over implicit, and the Zen of Python.** Prefer straightforward functions, descriptive names, meaningful type hints, and native Python and DuckDB features. Make control flow, configuration, and side effects visible. An engineer should be able to trace an operation without navigating layers of indirection.
- **YAGNI.** Build for the current milestone and demonstrated needs. Add abstractions, extension points, and optimizations when a concrete requirement or measured failure justifies them. Apply the same standard to new UIs, agent frameworks, servers, and vector services.
- **Single Responsibility and Separation of Concerns.** Keep ingestion, storage, retrieval, ranking, and orchestration logically separate. Group closely related operations in cohesive modules with clear boundaries.
- **Composition over inheritance.** Compose small functions and components. Use classes where encapsulating state or behavior materially improves the code.
- **DRY and the Rule of Three.** Reuse established code and remove meaningful duplication. Prefer waiting for three real uses to reveal a stable pattern before extracting a new abstraction.
- **Fail fast and test behavior.** Validate critical configuration and artifacts before prediction starts. Handle recoverable failures at their boundaries and preserve local fallback. Verify behavior through normal entry points and realistic failure cases.
- **Progressive enhancement.** Deliver the smallest working baseline, measure it, and improve the failures that affect the score or delivery contract. Preserve working functionality and collected data. Keep refactors small, behavior-preserving, and tied to an immediate maintenance benefit.

## Verification-first workflow

Adapted from Lauren Tan's (@poteto) verification-first and deterministic-guardrail approach ([verification discussion](https://poteto.fyi/en/prompts/), [source ledger](https://poteto.fyi/en/sources/)). The checklist below is Morbitype-specific, not a verbatim quotation.

- Before editing, identify the observable success condition and the existing command, fixture or test that can prove it. For a bug, reproduce it first where practical.
- Make the smallest coherent change; review the diff and trace the actual execution path. Do not repeatedly run the entire suite after every small edit.
- Verify through real entry points: run the data integration or prediction CLI on representative inputs, read back stored data or generated JSONL, and inspect exit status, output, invariants and scorer results. Passing unit tests alone does not establish that the application works.
- Prevent repeated mistakes at the strongest practical layer: simplify the design or make invalid states hard to represent; then use types, existing lint rules, regression tests or a small executable check. Keep prose instructions only for decisions that require judgment. Prefer improving existing checks over adding tooling or custom frameworks.
- When a check fails, fix the underlying cause, replay the failing case, and rerun affected checks. Never weaken assertions, modify the official scorer or datasets, or suppress errors to obtain a green result.

### End-of-task verification

Run the relevant checks against the final implementation, not an earlier revision. For a completed implementation milestone:

1. Run the actual affected CLI/workflow and inspect its output, including realistic failure or fallback behavior.
2. Run the full test suite: `uv run --locked pytest`.
3. Run relevant project scripts, including the official scorer once predictions exist; record actual metrics and per-note errors. For retrieval changes, compare candidate recall with the previous baseline.
4. Run lint and formatting checks: `uv run --locked ruff check .` and `uv run --locked ruff format --check .`. Resolve relevant issues; do not reformat unrelated files.
5. Verify the exact Docker command from the brief when the runtime is available, including CPU/no-key execution and output coverage. For delivery, use a clean build and test offline dependency/artifact loading.
6. Update README, setup instructions, architecture/plan and DECISIONS.md only where behavior or decisions changed. Keep documentation consistent with executable code and measured results.
7. Inspect the final diff and report commands, pass/fail/not-run status, metrics, unresolved blockers and the actual tested revision. Do not claim completion without the required evidence.

For documentation-only changes, inspect the changed content and links; mark unrelated runtime checks not applicable. Use existing scripts and tests rather than building a new verification framework. Preserve time for the next milestone and final submission.

## Hard invariants

- Input/output JSONL, one output per input ID, best-first maximum three unique valid codes. Write predictions incrementally. Supplied MMS list is authoritative; no gold labels in inference, hardcoded dev answers or modifications to official datasets/scorer.
- Clean clone must support `docker compose run coder /in/notes.jsonl /out/predictions.jsonl`. CPU-only, 8 CPUs, 16 GB, 300 notes, 60 minutes, total $1 API spend.
- Grading network only OpenAI and Anthropic via HTTPS_PROXY. No-key and API-error paths must predict locally for every note. WHO and model downloads belong to ingestion/build time; no runtime downloads or external databases. Groq/Gemini are development-only.
- Do not commit credentials, .env, access tokens or unlicensed source data. Do not log raw clinical notes, prompts or secrets by default. Existing logger is not a redaction guarantee. Use de-identified/synthetic notes for external development APIs.
- Validate artifacts and model revisions; ensure Docker CPU defaults. NPU/GPU is optional local acceleration, never a grading dependency.
- Cap external requests conservatively using actual usage, verified prices, timeouts and reserved completion budget. If budget/time/credentials fail, emit local predictions.

## Retrieval direction

DuckDB 2.0 is the selected persistent knowledge base. Start with FTS and native exact cosine. Consider an optional in-memory FAISS IndexFlatIP built from stored vectors only if a small measured comparison justifies it; do not add VSS or a separate persistent index by default. Keep the same corpus, encoder, fusion and clinical ranking contract. Historical alternatives in architecture.md are not current requirements.

## Current milestone

Preserve the verified retrieval implementations and extend them with clinical reranking. Use a lexical-preserving candidate union for the LLM context and the strongest measured local RRF configuration for fallback. Runtime auto-selection permits OpenAI/Anthropic only. Groq GPT-OSS is available through an explicit development evaluation option. Keep direct SDK calls, bounded run-level cost/time, candidate validation and incremental JSONL. The user deferred Docker image testing for this milestone; clean-clone image verification remains a submission requirement. See the [clinical ranking report](docs/discussions/clinical-ranking.md).
