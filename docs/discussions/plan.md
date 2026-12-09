# Incremental implementation plan

Updated 2026-12-09. Follow the [brief](../BRIEF.md), [architecture](architecture.md), [discussion record](discussions.md) and [AGENTS.md](../../AGENTS.md). Lexical retrieval is verified. OpenVINO embeddings and exact semantic/hybrid retrieval extend the same flow.

```mermaid
flowchart LR
  W["Complete: DuckDB taxonomy, WHO enrichment and FTS build"] --> A["P0: CLI and title BM25"]
  A --> B["P0: Docker smoke"]
  A --> C["P1: Hybrid retrieval"]
  C --> D["P1: Optional LLM ranking"]
  D --> E["P0: Evaluation and cap checks"]
  B --> E
  E --> F["P0: Fresh clone and bundle"]
```

## Completed — Data integration and knowledge base

- [x] Inspect the workspace, supplied MMS, settings, scorer and official WHO API. Verify the live JSON-LD for an ordinary category, a residual code, uncoded blocks and the release root.
- [x] Import the 18,375 supplied codes into a pinned DuckDB 2.0.1 artifact, preserving all original fields, the source URI and the source SHA-256.
- [x] Build a versioned WHO client and resumable enrichment command. Validate a sample, then enrich all 18,375 categories and their 815 additional ancestors. Verify exact taxonomy parity, the rooted hierarchy, and the cached resume path.
- [x] Store raw and normalized provenance locally, record failure history, and build title-only and enriched FTS snapshots. Verify offline FTS reads with the already installed Windows extension, including numeric terms.
- [x] Install the locked workspace on CPython 3.14.6 and verify binary-only dependency resolution for the candidate ML stack on Windows and Linux x86-64. Model import, inference and NPU execution remain untested.
- [ ] Choose how the enriched artifact can be packaged under the WHO license. Until then the local artifact stays ignored, and the title-only corpus can be built from the supplied data.

## P0 — Runnable baseline and deployment contract

- [x] Replace the placeholder prediction entry point with a CLI that opens the title-only DuckDB artifact and reads note JSONL.
- [x] Query the existing FTS snapshot, rank and validate codes deterministically, flush each output line and emit a valid fallback for queries with no match.
- [x] Run the official scorer and record top-1, top-3, coverage, invalid codes and per-note results for title-only FTS. Measure recall@10/20/50.
- [x] Score enriched FTS against the title-only baseline using the existing snapshots.
- [x] Build the CPU-only `coder` image from the supplied taxonomy and verify the exact Compose command from a clean clone without API keys. Add proxy and key forwarding when hosted ranking is implemented.

### Lexical baseline results

| FTS corpus and query | Official score / 75 | Top-1 | Top-3 | Recall@10 | Recall@20 | Recall@50 |
|---|---:|---:|---:|---:|---:|---:|
| Full note | 9.6 | 10.0% | 18.3% | 33.3% | 41.7% | 53.3% |
| Diagnosis section or recent clinician turns, with full-note fallback | 16.7 | 20.0% | 26.7% | 48.3% | 58.3% | 66.7% |
| WHO-enriched corpus, same focused query | 35.0 | 41.7% | 56.7% | 71.7% | 80.0% | 86.7% |

Both focused runs produced predictions for all 60 dev notes with zero invalid codes. Final single-thread retrieval on Windows took 21.81 ms at p50 and 23.84 ms at p95 for titles, and 25.68/29.48 ms for enriched text. These are warm query timings, excluding artifact loading. Enrichment improved 21 top-three misses and regressed three prior hits. It recovered 15 notes into the first 50 candidates while losing three. There were 18 remaining ranking misses and eight retrieval misses in the enriched run.

The runtime uses one DuckDB thread to keep floating-point BM25 sums stable. With eight threads, `dev-060` alternated between tied candidates across executions and limits. After the change, both top-3 predictions and all 60 top-50 candidate lists matched repeated evaluations for each corpus.

Final verification passed all 17 tests, relevant Ruff checks, documentation link checks and the exact offline Docker command. The final Docker title-only score was 16.7/75. Repository-wide Ruff still reports the supplied scorer's existing FURB122 finding and formatting difference.

A clean clone at `d4fd0d3` passed `docker compose build --no-cache coder` and the assessment command `docker compose run coder /in/notes.jsonl /out/predictions.jsonl`. With container networking disabled and no keys, it emitted 63 valid predictions covering the dev set and three synthetic smoke cases. The official Docker dev score matched the local score.

```bash
uv run --locked morbitype --db artifacts/title-only.duckdb --mode lexical --ranker off data/dev_notes.jsonl out/predictions.jsonl
uv run --locked python scripts/score.py --gold data/dev_notes.jsonl --pred out/predictions.jsonl --mms data/mms-2026-01.json --per-note out/per_note.jsonl
uv run --locked python scripts/evaluate_retrieval.py --db artifacts/title-only.duckdb --gold data/dev_notes.jsonl --per-note out/title-candidates.jsonl
```

The optional per-note report contains the note ID, style, accepted codes, ordered candidates, first gold rank, and failure stage. It omits note text. A `ranking` miss has gold at ranks 4–50, while a `retrieval` miss has no gold in the first 50.

| Style | Notes | Top-1 hits | Top-3 hits |
|---|---:|---:|---:|
| Typed consult | 29 | 6 | 7 |
| Short consult | 16 | 3 | 3 |
| Ambient transcript | 15 | 3 | 6 |

For enriched FTS, typed consults had 15 top-1 and 19 top-3 hits, short consults had six and eight, and transcripts had four and seven.

Inspected title-only failures include parent and residual specificity (`dev-004` and `dev-010`, each gold rank 5), unrelated lexical matches (`dev-007`, gold rank 33), and terminology gaps (`dev-005` and `dev-008`, gold outside the first 50). Enrichment moved `dev-004`, `dev-005`, `dev-007`, and `dev-008` to rank 1. It worsened `dev-014` from rank 1 to 11, `dev-040` from rank 2 to outside 50, and `dev-046` from rank 1 to 4. The remaining errors support further work on specificity and candidate ranking. These are exploratory results on the 60 supplied notes, with no measured hidden-set accuracy.

For the enriched comparison, change `--db` to `artifacts/icd11.duckdb` on the prediction and evaluation commands. Use distinct output filenames and pass the enriched prediction file to the scorer's `--pred` option. The local `artifacts/lexical/` directory contains `title-` and `enriched-` predictions, scorer rows, metrics and candidate reports.

## P1 — Hybrid retrieval

Selected persistent store: [DuckDB 2.0](duckdb.md). Start with FTS + native exact cosine. Optionally timebox a comparison against startup-built FAISS IndexFlatIP on the same vectors; keep one shared ranking pipeline. VSS is deferred. Do not block a runnable submission on the comparison.

[Hybrid retrieval diagram](diagrams/hybrid-retrieval.svg) · [Hardware allocation diagram](diagrams/hardware-acceleration.svg)

- [x] Integrate multilingual E5 Small at a pinned revision through native OpenVINO CPU, with the matching tokenizer, masked mean pooling, query/passage prefixes and normalization. The optional NPU probe rejected FP32.
- [x] Persist model/corpus manifests and one vector per category in both existing snapshots. Package model weights and title-only vectors in Docker and retain lexical fallback.
- [x] Fuse the first 50 unique codes from each retriever using equal-weight RRF with k=60. Evaluate lexical, semantic and hybrid retrieval with the same clinical query preparation.

The implementation extends `embeddings.py`, `retrieval.py`, the existing prediction CLI and evaluation script, with packaged SQL queries and regression tests.

### Building and evaluating embeddings

```bash
uv sync --locked --all-packages
uv run --locked python -m morbitype.embeddings --download --db artifacts/title-only.duckdb
uv run --locked python -m morbitype.embeddings --db artifacts/icd11.duckdb
uv run --locked morbitype --db artifacts/icd11.duckdb --mode hybrid --ranker off in/notes.jsonl out/hybrid.jsonl
uv run --locked python scripts/evaluate_retrieval.py --db artifacts/icd11.duckdb --mode hybrid --gold data/dev_notes.jsonl --per-note out/hybrid-candidates.jsonl --predictions out/hybrid.jsonl
uv run --locked python scripts/score.py --gold data/dev_notes.jsonl --pred out/hybrid.jsonl --mms data/mms-2026-01.json
```

Use `--mode lexical` or `--mode semantic` for the other comparisons, and use distinct output paths. The encoder hashes the corpus and resumes saved batches. Repeating a completed compatible build reuses its vectors. A changed model or corpus requires `--rebuild`. Successful inserts remain available after interruption. Texts are grouped by length within the pending batch list to reduce padding.

Model files come from [multilingual E5 Small](https://huggingface.co/intfloat/multilingual-e5-small/tree/614241f622f53c4eeff9890bdc4f31cfecc418b3) under its MIT model license. Docker downloads the pinned files during build and retains them beside the title-only database. Runtime encoding loads local files and never calls the model repository.

| Corpus | Mode | Official score / 75 | Top-1 | Top-3 | Recall@10 | Recall@20 | Recall@50 |
|---|---|---:|---:|---:|---:|---:|---:|
| Titles | Lexical | 16.7 | 20.0% | 26.7% | 48.3% | 58.3% | 66.7% |
| Titles | Semantic | 15.4 | 18.3% | 25.0% | 35.0% | 46.7% | 56.7% |
| Titles | Hybrid | 20.0 | 25.0% | 30.0% | 45.0% | 58.3% | 75.0% |
| Enriched | Lexical | 35.0 | 41.7% | 56.7% | 71.7% | 80.0% | 86.7% |
| Enriched | Semantic | 17.9 | 20.0% | 31.7% | 46.7% | 55.0% | 65.0% |
| Enriched | Hybrid | 34.6 | 41.7% | 55.0% | 68.3% | 75.0% | 85.0% |

All six runs cover all 60 IDs with zero invalid codes. At that milestone lexical remained the default because enriched lexical exceeded equal-weight hybrid. The clinical-ranking increment below records the newer weighted comparison and automatic fallback defaults.

| Corpus | Mode | Warm p50 / p95 milliseconds |
|---|---|---:|
| Titles | Lexical | 23.40 / 26.55 |
| Titles | Semantic | 37.93 / 57.06 |
| Titles | Hybrid | 60.14 / 78.68 |
| Enriched | Lexical | 27.86 / 31.50 |
| Enriched | Semantic | 38.42 / 56.41 |
| Enriched | Hybrid | 67.61 / 89.97 |

Timings were measured sequentially after corpus generation and the initial Docker build finished. They include query preparation, CPU query encoding for dense modes, and SQL retrieval. They exclude model loading and compatibility checks. Semantic-only retrieval bypasses BM25 unless it needs lexical fallback.

| Enriched lexical miss | Semantic gold rank | Hybrid gold rank |
|---|---:|---:|
| dev-002 | 3 | 11 |
| dev-003 | Outside 50 | Outside 50 |
| dev-012 | 9 | 18 |
| dev-019 | Outside 50 | Outside 50 |
| dev-040 | 11 | 23 |
| dev-044 | Outside 50 | Outside 50 |
| dev-051 | Outside 50 | Outside 50 |
| dev-056 | Outside 50 | Outside 50 |

Fusion recovers three of eight lexical misses into the top 50, but loses four other hits (`dev-041`, `dev-042`, `dev-050`, `dev-057`). It adds five top-three hits and loses six, retaining 28 of the 34 lexical top-three hits. These measured tradeoffs leave improved clinical ranking for a subsequent phase.

Both artifacts contain 18,375 valid vectors. A repeat build reused the completed title and enriched vectors in 0.49 and 0.59 seconds respectively. An interrupted enriched build resumed from committed batches. Grouping pending texts by length reduced padding work. The optional NPU probe rejected FP32, so the supported path remains CPU.

A clean clone of `38dc9cd` completed a no-cache Docker build including model downloads and corpus encoding. With networking disabled, the exact assessment command scored 16.7/75 and an explicit hybrid run scored 20.0/75, both with complete coverage. A separate Docker run with a missing model directory exercised lexical fallback and scored 16.7/75.

The final working-tree Docker build also passed after semantic-only execution was moved ahead of BM25. Offline lexical, semantic and hybrid runs each emitted 60 valid predictions. Semantic and hybrid reproduced scores of 15.4/75 and 20.0/75.

Final local verification passed all 20 tests, relevant Ruff checks and 69 local documentation links. All 360 per-note evaluation rows matched official scorer outputs and contained unique valid codes. Repository-wide Ruff continues to flag the supplied scorer's original FURB122 and formatting issues.

## P1 - Clinical ranking

- [x] Preserve historical retrieval rankings, expose typed scores/ranks and configurable RRF weights, and add lexical-preserving candidate union.
- [x] Separate CLI processing from orchestration, runtime encoding from build operations, and validate vectors before marking a manifest complete.
- [x] Add batched candidate metadata, original-note clinical reasoning prompt, candidate-restricted structured output and deterministic local fallback.
- [x] Verify published allowed model IDs/prices and implement direct SDK calls, proxy support, a conservative $0.90 run budget and bounded requests.
- [x] Compare local retrieval on all 60 dev notes and choose measured fallback defaults.
- [x] Complete a paced, balanced 12-note Groq comparison on each artifact and six independent synthetic cases on each. Account-level OpenAI/Anthropic access remains unverified without their keys.
- [x] Complete final checks and record hosted metrics. Docker image testing is deferred by the user for this milestone.

Implementation and actual results are maintained in the [clinical ranking report](clinical-ranking.md). Groq results are development-only. The clean-clone artifact remains title-only.

## Finalization refactor (pending local verification)

The refactor branch reorganizes retrieval into `retrieval/search.py` and `retrieval/fusion.py`, clinical ranking into `ranking/client.py` and `ranking/context.py`, and evaluation into `evaluation.py` with the existing script as a thin entry point. Automatic clinical ranking and local fallback now reuse one retrieval result. Existing model, schema, fusion weights and development key rotation remain. No new accuracy or latency result is claimed until local evaluation.

The optional compressed WHO archive can now be exported from the existing full cache and restored before indexing inside Docker. See the [offline build instructions](../../data_integration/README.md#offline-enriched-build) and [source attribution](../../data/WHO-NOTICE.md). The archive must be inspected and committed by the user if appropriate; it is not included in this branch yet. The title-only path remains available. Verify both clean-clone build paths and use the official scorer for final numbers.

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
