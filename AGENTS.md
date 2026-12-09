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
- At each milestone run targeted tests and inspect the diff; at the end run the full test suite, scripts, Ruff checks and formatting checks, scorer and Docker smoke test. Report actual commands, results and failures. Do not claim a test passed unless run.
- Use an Elephant/Goldfish-style workflow: retain context in documents, review each increment against the brief, and use a fresh-context reviewer when actually available. A same-context critique is not an independent review.
- Keep README at most one page for submission; detailed reasoning belongs in docs/discussions and the decision log. Update architecture and plan when implementation changes.

## Hard invariants

- Input/output JSONL, one output per input ID, best-first maximum three unique valid codes. Write predictions incrementally. Supplied MMS list is authoritative; no gold labels in inference, hardcoded dev answers or modifications to official datasets/scorer.
- Clean clone must support `docker compose run coder /in/notes.jsonl /out/predictions.jsonl`. CPU-only, 8 CPUs, 16 GB, 300 notes, 60 minutes, total $1 API spend.
- Grading network only OpenAI and Anthropic via HTTPS_PROXY. No-key and API-error paths must predict locally for every note. WHO and model downloads belong to ingestion/build time; no runtime downloads or external databases. Groq/Gemini are development-only.
- Do not commit credentials, .env, access tokens or unlicensed source data. Do not log raw clinical notes, prompts or secrets by default. Existing logger is not a redaction guarantee. Use de-identified/synthetic notes for external development APIs.
- Validate artifacts and model revisions; ensure Docker CPU defaults. NPU/GPU is optional local acceleration, never a grading dependency.
- Cap external requests conservatively using actual usage, verified prices, timeouts and reserved completion budget. If budget/time/credentials fail, emit local predictions.

## Retrieval direction

DuckDB 2.0 is the selected persistent knowledge base. Start with FTS and native exact cosine. Consider an optional in-memory FAISS IndexFlatIP built from stored vectors only if a small measured comparison justifies it; do not add VSS or a separate persistent index by default. Keep the same corpus, encoder, fusion and clinical ranking contract. Historical alternatives in architecture.md are not current requirements.

## First implementation task

Make a title-only local retrieval baseline and CLI runnable now, in parallel with a small WHO enrichment sample. Do not wait for complete enrichment or NPU setup. See the plan for acceptance gates. No new UI, agent framework, server or vector service unless evidence justifies it.
