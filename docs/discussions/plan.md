# Incremental implementation plan

Status: tentative, 2026-12-09. Follow [brief](../BRIEF.md), [architecture](architecture.md), [discussion record](discussions.md) and root [AGENTS.md](../../AGENTS.md). This plan is a working checklist, not a claim of completion. Prioritize a valid submission over enhancements. Reassess deadline and local unpushed work first.

```mermaid
flowchart LR
  A["P0: CLI and title BM25"] --> B["P0: Docker smoke"]
  A --> C["P1: Hybrid retrieval"]
  W["WHO sample then enrichment"] --> C
  C --> D["P1: Optional LLM ranking"]
  D --> E["P0: Evaluation and cap checks"]
  B --> E
  E --> F["P0: Fresh clone and bundle"]
```

## P0 — Runnable baseline and deployment contract

- [ ] Inspect actual working tree; preserve existing source and decisions. Fix CLI entry point and portable settings paths; remove placeholder credentials. Check Python dependency compatibility and adjust workspace consistently only if needed.
- [ ] Load authoritative supplied MMS codes and note input; implement title-only BM25 retrieval, deterministic ranking and validation. Add optional diagnosis section extraction if simple. Output each ID once, max three unique valid codes, flush immediately. If a query has no matches, retain a deterministic valid ranked fallback rather than crash.
- [ ] Run scorer and record top-1/top-3, coverage, invalid and per-note results. Measure retrieval recall@10/20/50. Do not consume gold fields in inference.
- [ ] Add early minimal Dockerfile/compose.yaml with service coder, CLI entry point, input/output mounts documented, CPU defaults and proxy/key environment forwarding. Verify exact brief command on representative notes, including no key. Keep this valid even if later work stops.

Proposed files: root pyproject.toml, uv.lock, .python-version only if necessary; src/morbitype/settings.py, cli.py, taxonomy.py, retrieval.py, pipeline.py; tests/test_pipeline.py; Dockerfile, compose.yaml, .dockerignore, .env.example. Names may change to fit existing code.

## P1 — Knowledge enrichment (parallel to P0, timeboxed)

- [ ] Inspect user-reported existing WHO client and official API responses; test a small sample before full download. Pin MMS 2026-01, use supplied URI/code list. Keep secrets local.
- [ ] Implement reusable auth/token refresh, pooled HTTP, bounded concurrency and retries; resumable cache where licence permits; preserve source and normalization provenance. Capture synonyms, index terms, definitions, inclusions, exclusions and hierarchy where available.
- [ ] Join without changing allowlist; fall back to supplied title for missing records. Report field coverage and errors. Check WHO licensing before packaging.
- [ ] Re-score enriched BM25 against baseline. If ingestion cannot finish, continue with titles/partial enrichment; record limitation.

Proposed files: data_integration/pyproject.toml, README.md, src/data_integration/{client,schemas,enrichment,cli}.py; licensed normalized data/processed/icd11.jsonl and optional local raw cache; tests/test_enrichment.py. Avoid unnecessary runtime dependency on WHO client.

## P1 — Hybrid retrieval

Selected persistent store: [DuckDB 2.0](duckdb.md). Start with FTS + native exact cosine. Optionally timebox a comparison against startup-built FAISS IndexFlatIP on the same vectors; keep one shared ranking pipeline. VSS is deferred. Do not block a runnable submission on the comparison.

[Hybrid retrieval diagram](diagrams/hybrid-retrieval.svg) · [Hardware allocation diagram](diagrams/hardware-acceleration.svg)

- [ ] Start multilingual E5 small, model revision pinned. Generate normalized corpus embeddings once; query uses identical model/pooling/prefix. Verify CPU; optional OpenVINO NPU/GPU locally, timebox debugging to 15 minutes. Use CPU if unavailable.
- [ ] Persist DuckDB taxonomy, relationships, FTS index, embeddings and manifest; package matching FTS extension and encoder weights during build. Load once, validate model/corpus consistency. If FAISS is tested, build IndexIDMap + IndexFlatIP from stable DuckDB vector IDs at startup, with native fallback and no separate persistent index. Measure startup, warm latency, peak memory and exact top-k agreement before enabling it.
- [ ] Fuse unique code rankings via RRF, compare full-note and diagnosis-focused queries. Use starting top 30–50 each, 20–30 fused. Evaluate recall@k, exact-match score, latency and memory. Stop adding models if gains are not justified.

Proposed files: src/morbitype/embeddings.py, retrieval.py, taxonomy.py; data_integration indexing command or scripts/build_index.py; artifacts manifest, indexes, model weights or Docker build download; tests/test_retrieval.py. Use one shared encoder implementation.

## P1 — Optional LLM ranking

[Clinical ranking diagram](diagrams/clinical-ranking.svg) · [Fallback diagram](diagrams/fallback-workflow.svg)

- [ ] Select actual available inexpensive allowed model with verified token pricing; use direct SDK and structured output. Local development may use Groq/Gemini on appropriate data only; grading config must reject non-allowed endpoints.
- [ ] Compute local prediction first. Pass note and compact candidate metadata; select evidence-supported diagnosis, distinguish negation/history/uncertainty, specificity and residual codes. Validate against candidate set and authoritative allowlist; fill valid missing slots from local rank.
- [ ] Track actual usage and conservative pre-call estimate, reserve time/cost for remaining notes. Bound requests/timeouts/output/retries. Fall back on missing key, malformed output, API refusal, budget or deadline guard. No raw note logging.
- [ ] Compare official score with local-only path. Add query refinement or hierarchy lookup only for observed recall/specificity failures. Dedicated cross-encoder is optional, not a prerequisite.

Proposed files: src/morbitype/llm.py, ranking.py, pipeline.py, settings.py; tests/test_llm.py and test_budget.py. If deadline is tight, submit local-only solution rather than a broken LLM path.

## P0 — Evaluation and submission

- [ ] Create independent, verified synthetic/de-identified cases across unseen chapters, multilingual text, negation, uncertainty, comorbidity, sibling/parent specificity and unspecified codes. Cite versioned WHO evidence and flag uncertain labels. Keep them separate from development; do not claim hidden score is measured.
- [ ] Test malformed model responses, duplicates, unknown codes, missing key, provider timeout/budget refusal, index mismatch and empty/short notes. Confirm JSONL coverage and zero invalid codes. Run official scorer unchanged.
- [ ] Measure CPU latency and peak memory on representative run; estimate 300-note cost and runtime with assumptions, distinguish measured from extrapolated results. Target margin (<$0.80 and <45 minutes) is optional, not official scoring threshold.
- [ ] Run `uv run pytest`, `uv run ruff check .`, `uv run ruff format --check .` (adjust only for actual tooling). Inspect diffs, verify clean clone Docker build and exact command with no key and, if possible, allowed API through proxy.
- [ ] One-page README: actual dev score out of 75, reasoned hidden estimate out of 100, data/provenance, beyond-dev evaluation, one genuine AI-tool error caught. Decision log maintained throughout; ensure accessible as DECISIONS.md. Record true hours.
- [ ] Verify secrets and data permissions; create `git bundle create KayvanShah.bundle --all`; verify bundle and clean clone. Attach bundle to existing SUGEN email thread and include hours. No squash, no invented evidence.

Official score command (from repo root, after output directory exists):

```bash
uv run python scripts/score.py --gold data/dev_notes.jsonl --pred out/predictions.jsonl --mms data/mms-2026-01.json --per-note out/per_note.jsonl
```

## Acceptance gates

| Gate | Evidence |
|---|---|
| Minimum | Valid incremental JSONL; all IDs; no invalid codes; CPU/no-key; exact Docker command; scorer result |
| Retrieval improvement | Measured recall and score improve or documented reason to revert |
| LLM improvement | Measured benefit, validated responses and cap-safe local fallback |
| Submission | Clean clone, independent cases, real decision history, one-page README, verified bundle and hours |

Do not make optional NPU, complete WHO enrichment, cross-encoder, agent framework, extensive ablation, UI or managed vector database a release blocker. Keep a concise unresolved-issues section in the final implementation report. 
