# Morbitype architecture

Status: **current-state snapshot + tentative target**, 2026-12-09. Source: repository main at commit `3138f400c7cb2bafd93aaff2e4f3ba2cc0ddfb2b661c07c343a8d2b6fae81996`, [brief](../BRIEF.md) and [scorer](../../scripts/score.py). Local unpushed work is unknown. No inference benchmarks have been run for this document.

## Problem and contract

An outpatient consultation may be a short note, a typed note or an ambient transcript. Return the most specific diagnosis supported by the text, without inventing unsupported clinical detail. Gold can contain alternative accepted codes. The scorer compares normalized code stems, not semantic similarity; parent codes do not get partial credit.

The submission processes 300 unseen notes, on 8 CPUs / 16 GB RAM / no GPU, within 60 minutes and $1 total hosted-model spend. Core: 225 notes worth 75 points (50 top-1, 25 top-3). Generalisation: 75 notes worth 25 points (16.7 top-1, 8.3 top-3 approximately). Dev has 60 notes; use official scorer and per-note errors. Every ID must have predictions even without keys. Clean-clone Docker build and execution are mandatory.

## Current architecture (as inspected)

```mermaid
flowchart LR
  subgraph Repository
    A["Supplied MMS JSON"]
    B["Dev notes and example JSONL"]
    C["Official scorer"]
    D["uv workspace"]
    E["morbitype package: settings and logging"]
    F["data_integration: placeholder main"]
    G["README and empty decision log"]
    D --> E
    D --> F
    A --> C
    B --> C
  end
```

| Component | Observed state |
|---|---|
| Root pyproject and uv.lock | Python >=3.14, uv_build; Pydantic/settings/Rich; workspace contains data_integration |
| src/morbitype/settings.py | Common settings, WHO credential placeholders, path discovery and directory creation |
| src/morbitype/utils/logger.py and operation.py | Rich/rotating logger, extra fields, operation timings; no general redaction implementation observed |
| data_integration/src/data_integration/__init__.py | Prints placeholder; no pushed WHO HTTP client |
| Root CLI | Entry point morbitype:main references empty __init__.py |
| data and scripts | Original assessment files and scorer present |
| Runtime | No retrieval, prediction, LLM, tests or Docker configuration observed |

Fix project-root discovery for installed package/container (explicit project/data path); remove placeholder WHO credentials and correct CLI target. Check dependency compatibility before changing Python. Preserve workspace separation without creating cyclic package dependencies: choose a small shared interface or keep build-only client configuration in integration package.

## Proposed architecture

![End-to-end architecture](diagrams/end-to-end-architecture.svg)

*Illustration of the proposed build/runtime boundary; not a depiction of implemented features.*

```mermaid
flowchart TD
  subgraph Build["Offline ingestion / image build"]
    M["Supplied MMS 2026-01 allowlist"]
    W["WHO versioned API with credentials"]
    R["Resumable raw responses if licensing permits"]
    N["Normalize and join by entity URI / code"]
    M --> N
    W --> R --> N
    N --> C["Local taxonomy and hierarchy"]
    C --> L["BM25 index"]
    C --> E["Local encoder: E5 small"]
    E --> F["FAISS exact normalized inner product"]
    C --> V["Manifest: model revision, corpus, row mapping"]
  end
  subgraph Run["CPU grading runtime"]
    I["Input note JSONL"] --> Q["Full note + diagnosis-focused query"]
    Q --> B["BM25 search"]
    Q --> D["Dense search"]
    B --> X["RRF and deduplicate by code"]
    D --> X
    X --> P["Local ranked candidates"]
    P --> K{"Allowed API and budget available?"}
    K -->|Yes| S["Single structured LLM ranking"]
    K -->|No| T["Use local ranking"]
    S -->|Valid| U["Validate, dedupe, fill from local"]
    S -->|Error / invalid| T
    T --> U
    U --> O["Incremental top-3 JSONL"]
  end
  L --> B
  F --> D
  C --> S
  M --> U
```

### Ingestion and indexing

![WHO offline data integration](diagrams/data-integration.svg)

Use the existing data_integration package for WHO OAuth client credentials, pooled HTTP, bounded concurrency, timeouts/retries, token reuse/refresh, resumable cache and version-pinned entity retrieval. User reports having WHO credentials/client locally; inspect before writing another client. Verify actual API response schema and licence against official docs. Join to supplied codes and preserve original files. Missing metadata falls back to titles. Track failures, coverage, release/language and source provenance.

Suggested normalized entity fields: code, title, URI, chapter, leaf/residual flags, depth, definitions, synonyms/index terms, inclusion/exclusion terms, parent/child relationships where available. Treat exclusions separately from positive retrieval content. An ICD category is the initial retrieval unit, not arbitrary chunks. If one embedding per code loses synonyms, consider per-term embeddings aggregated by code. Retain hierarchy for specificity; never force a child or residual code without evidence.

Index artifact manifest: corpus fingerprint, release, model ID/revision, text construction, prefix/pooling/normalization, dimension, row-to-code mapping, index versions. Rebuild or fail clearly on mismatch. Store licensed artifacts in repo/image; do not assume WHO redistribution permission or Git LFS availability.

### Retrieval and ranking

![Hybrid retrieval and optional reranking](diagrams/hybrid-retrieval.svg)

![Clinical code selection](diagrams/clinical-ranking.svg)

Baseline: title-only BM25, then enriched BM25. Candidate hybrid: BM25S plus FAISS IndexFlatIP with unit-normalized multilingual E5 small embeddings, RRF (starting k=60). Start with top 30–50 per retriever, fused shortlist 20–30; evaluate recall at 10/20/50 and avoid treating fusion scores as calibrated confidence. Compare full note and diagnosis section queries; do not erase evidence or negation. Character n-grams or abbreviation mappings are potential additions if errors justify them.

E5 requires query/passage prefixes. Use identical encoder revision, pooling, truncation and normalization for corpus and query. For ~18k categories, exact dense search is sufficient. Chroma is an alternative, not a requirement. Optional cross-encoder can improve local ordering only if measured benefit exceeds CPU cost. LLM receives original note plus compact candidate code/title and relevant details. It distinguishes current diagnosis, history, negation, uncertainty, specificity and unspecified codes; output is bounded and validated. A retrieved shortlist can miss the gold code: diagnose recall before prompt changes. If needed, try a bounded search refinement, not an unrestricted agent loop.

### Selected knowledge base: DuckDB 2.0

The user selected DuckDB 2.0 after the original design discussion. The FAISS/BM25S diagrams above are retained as historical alternatives; the current direction is DuckDB as persistent taxonomy, hierarchy and vector store, FTS/BM25 for lexical retrieval, native exact cosine by default, and optional startup-built FAISS for acceleration. VSS is deferred. See [DuckDB Q&A, including FAISS](duckdb.md#q5-would-faiss-on-top-of-duckdb-be-better). No migration or performance result is implied by this selection.

![DuckDB vector backend options](diagrams/duckdb-faiss-vss-options.svg)

### Runtime sequence and failure handling

![Deterministic fallback workflow](diagrams/fallback-workflow.svg)

```mermaid
sequenceDiagram
  participant CLI
  participant R as Local retrieval
  participant G as Budget guard
  participant L as Allowed LLM
  participant V as Validator
  participant O as JSONL writer
  CLI->>R: Note text
  R-->>CLI: Ranked candidates
  CLI->>G: Remaining time and worst-case cost
  alt Key and safe budget
    CLI->>L: Note and compact candidates
    L-->>CLI: Proposed codes or failure
  else Missing key / cap / failure
    Note over CLI,R: Retain local ranked candidates
  end
  CLI->>V: Proposed ranking plus fallback
  V-->>CLI: Up to 3 valid unique codes
  CLI->>O: Write and flush result
```

Build time may use network; runtime model calls only api.openai.com/api.anthropic.com via HTTPS_PROXY. API keys supplied during grading; no key still yields prediction. Reserve time and spend, bound output including reasoning tokens, count retry costs conservatively and disable optional calls before caps. Default to one model call; keep provider/model configurable, confirm live pricing/access. Never log clinical text or credentials.

### Local hardware versus grading

![Hardware acceleration and CPU portability](diagrams/hardware-acceleration.svg)

Local Intel Core Ultra 9 386H with Windows-detected NPU: optional OpenVINO CPU/GPU/NPU selection; actual compilation and throughput unverified. Benchmark warm vs cold on representative texts. Fixed input shapes may be needed. Timebox experimentation and use CPU when necessary. Docker must use CPU with all weights packaged; NPU is not a prerequisite.

## Verification and open risks

- Main risk: low candidate recall on abbreviations, multilingual notes, excluded conditions and unseen chapters.
- Other risks: unsupported specificity; title-only corpus; API rate limits; licensing; dependency wheels on Python 3.14; model download at runtime; wrong model/index mapping; prompt injection in notes; incomplete outputs at cap; logger leakage.
- Test these with independent cases, mock failures, clean clone and CPU runtime. No accuracy or latency claims until measured. See [plan](plan.md) and [discussions](discussions.md).
