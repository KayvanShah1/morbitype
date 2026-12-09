# Morbitype architecture

Updated 2026-12-10 during finalization refactoring (runtime verification pending). The [brief](../BRIEF.md), [scorer](../../scripts/score.py) and [DuckDB selection](duckdb.md) govern the implementation.

## Current clinical ranking and finalization increment

`cli.py` owns argument parsing and incremental JSONL. `prediction.py` orchestrates retrieval, candidate context and optional clinical ranking. Retrieval returns typed candidates with lexical/cosine scores and ranks. The `retrieval/search.py` and `retrieval/fusion.py` modules perform search and rank fusion. Automatic hosted ranking and local fallback reuse a single retrieval result. Union preserves 50 lexical candidates and supplements the first 20 semantic hits, carrying both ranks and fusion scores into the prompt.

`ranking/context.py` fetches available metadata in one bound DuckDB query and builds the compact prompt. `ranking/client.py` manages the hosted SDK, structured schema, key rotation and shared budget. Candidate codes, titles and URIs are retained. The original note is retained. Metadata is compacted into rows with explicit column names to fit the conservative input bound. Hosted ranking can return fewer than three supported codes. Invalid responses fall back completely rather than adding unsupported diagnoses.

The automatic runtime uses OpenAI GPT-6 Luna or Anthropic Haiku 5.5, direct SDKs and fixed API endpoints. A single run-level ledger caps conservative reservations at $0.90, allows at most 256 output tokens, uses ten-second request timeouts with zero retries, and stops hosted calls before a 55-minute deadline. Unknown usage retains its reservation. Model loading stays local. No-key fallback uses title RRF 1:1 or enriched RRF 3:1, with lexical fallback if the encoder is unavailable.

Groq GPT-OSS 120B is an explicit development evaluator option. It uses the existing OpenAI SDK and `GROQ__API_KEYS` settings convention, without adding agent frameworks or route pools. Compose forwards only grading keys and HTTPS_PROXY, and permits proxy networking. Clean-clone image tests for the finalization increment remain pending. [Clinical ranking report](clinical-ranking.md)

## Problem and contract

An outpatient consultation may be a short note, a typed note or an ambient transcript. Return the most specific diagnosis supported by the text, without inventing unsupported clinical detail. Gold can contain alternative accepted codes. The scorer compares normalized code stems, not semantic similarity; parent codes do not get partial credit.

The submission processes 300 unseen notes, on 8 CPUs / 16 GB RAM / no GPU, within 60 minutes and $1 total hosted-model spend. Core: 225 notes worth 75 points (50 top-1, 25 top-3). Generalisation: 75 notes worth 25 points (16.7 top-1, 8.3 top-3 approximately). Dev has 60 notes; use official scorer and per-note errors. Every ID must have predictions even without keys. Clean-clone Docker build and execution are mandatory.

## Implemented knowledge base

```mermaid
flowchart LR
  S["Supplied MMS 2026-01 JSON"] --> I["Offline taxonomy import"]
  W["WHO v2 English MMS"] --> E["Resumable enrichment"]
  I --> D[("DuckDB 2.0.1")]
  E --> D
  D --> H["Hierarchy and coverage queries"]
  D --> F["Search documents and FTS snapshot"]
```

| Component | Implementation |
|---|---|
| Workspace | Python 3.14 and uv_build. The root package owns the DuckDB schema and shared settings. The data integration member owns HTTPX, WHO settings, artifact directory setup, and build reporting. |
| WHO client | Pooled HTTP, pinned release and language, token reuse and refresh, bounded workers and retries for entity requests. The shared logger records operation timings and aggregate counts. |
| Taxonomy and provenance | `categories` preserves all supplied fields and adds a release-qualified URI. `kb_manifest` records the source fingerprint and schema, API, release and language versions. |
| Enrichment | `who_entities` keeps normalized metadata, original JSON-LD, timestamps and both reported link directions. `who_terms` keeps labels and references with their term type and deprecation status. `who_failures` records unsuccessful targets. |
| Hierarchy | `hierarchy` derives edges from each fetched entity's parent field. Categories, uncoded blocks, chapters and the release root all use the same URI representation. |
| Lexical corpus | `search_content` supplies one document per valid code from the supplied title, WHO fully specified name, positive terms and short definition where available. `search_documents` and the FTS index are an explicit snapshot. |
| Prediction and grading | The local CLI opens a validated FTS snapshot read-only, searches offline and flushes one prediction per ID. The Docker service builds its index from the supplied taxonomy and optionally restores a cached WHO source archive. |

Application SQL lives in package-local Jinja templates. Python loads named statements and binds record values through DuckDB. The enrichment template uses Jinja for its fixed table names. [Schema and FTS](../../src/morbitype/sql/knowledge.sql.jinja) · [Enrichment](../../data_integration/src/data_integration/sql/enrichment.sql.jinja) · [Coverage](../../data_integration/src/data_integration/sql/reporting.sql.jinja)

The live run fetched all 18,375 supplied categories and 815 additional hierarchy entities in just over four minutes after the sample. All 19,190 entities were reachable from the release root through 19,189 parent edges. There were zero failed targets and zero unresolved parents. The supplied fields matched the original JSON row for row, including the title of one code whose WHO title differed. The data integration guide covers reproduction. [Build commands](../../data_integration/README.md)

## Selected retrieval direction

The baseline searches explicit diagnosis or impression text when available, then uses the latest clinician turns for transcripts and the full note when a focused query yields no results. DuckDB ranks by BM25 with code as the deterministic tie-breaker. The SQL joins to the supplied allowlist. A blank or unmatched note uses the same valid fallback on every run. [Retrieval SQL](../../src/morbitype/sql/retrieval.sql.jinja) · [Lexical evaluation](plan.md#lexical-baseline-results)

One DuckDB thread keeps BM25 sums stable across candidate limits. The existing title-only and enriched snapshots scored 16.7/75 and 35.0/75 respectively, with all dev IDs covered. The evaluator exports top-50 ranks and failure stages for each note without copying clinical text.

Multilingual E5 Small now runs locally through OpenVINO CPU. The model revision and file hashes are fixed in `encoder.py`. Corpus encoding uses the materialized search snapshot, `passage: ` prefixes, masked mean pooling and L2 normalization. Query encoding uses the shared clinical query preparation and `query: ` prefixes.

`embeddings` stores one `FLOAT[384]` per code. `embedding_manifest` records the model/tokenizer revision and hashes, pooling, prefixes, precision, maximum length and corpus fingerprint. Batch inserts support resume. A completed compatible corpus is reused, while a changed corpus requires explicit regeneration. Semantic retrieval uses native `array_cosine_similarity` and hybrid retrieval sums weighted reciprocal ranks with k=60 from the first 50 lexical and semantic candidates. [Embedding SQL](../../src/morbitype/sql/embeddings.sql.jinja)

The prediction CLI accepts `--mode lexical|semantic|hybrid` and falls back to lexical retrieval when local dense artifacts or inference are unavailable. Evaluation refuses to label a lexical fallback as semantic or hybrid. Model downloads are explicit build operations. Docker builds the vectors and packages pinned model files for offline execution. If the optional WHO source archive is present it restores that archive first; otherwise it builds the historical title-only artifact. The enriched image has not yet been verified.

## Historical BM25S and FAISS proposal

![End-to-end architecture](diagrams/end-to-end-architecture.svg)

*The original build/runtime proposal used separate lexical and FAISS indexes. The selected architecture uses the DuckDB artifact described above.*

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

### Original ingestion and indexing proposal

![WHO offline data integration](diagrams/data-integration.svg)

The initial proposal used the data_integration package for WHO OAuth, pooled HTTP, bounded concurrency, retries and a resumable cache. The investigation found existing credentials and settings. The build package now contains the client, and DuckDB holds the cache and normalized fields together.

Suggested normalized entity fields: code, title, URI, chapter, leaf/residual flags, depth, definitions, synonyms/index terms, inclusion/exclusion terms, parent/child relationships where available. Treat exclusions separately from positive retrieval content. An ICD category is the initial retrieval unit, not arbitrary chunks. If one embedding per code loses synonyms, consider per-term embeddings aggregated by code. Retain hierarchy for specificity; never force a child or residual code without evidence.

Index artifact manifest: corpus fingerprint, release, model ID/revision, text construction, prefix/pooling/normalization, dimension, row-to-code mapping, index versions. Rebuild or fail clearly on mismatch. Store licensed artifacts in repo/image; do not assume WHO redistribution permission or Git LFS availability.

### Original retrieval and ranking proposal

![Hybrid retrieval and optional reranking](diagrams/hybrid-retrieval.svg)

![Clinical code selection](diagrams/clinical-ranking.svg)

Baseline: title-only BM25, then enriched BM25. Candidate hybrid: BM25S plus FAISS IndexFlatIP with unit-normalized multilingual E5 small embeddings, RRF (starting k=60). Start with top 30–50 per retriever, fused shortlist 20–30; evaluate recall at 10/20/50 and avoid treating fusion scores as calibrated confidence. Compare full note and diagnosis section queries; do not erase evidence or negation. Character n-grams or abbreviation mappings are potential additions if errors justify them.

E5 requires query/passage prefixes. Use identical encoder revision, pooling, truncation and normalization for corpus and query. For ~18k categories, exact dense search is sufficient. Chroma is an alternative, not a requirement. Optional cross-encoder can improve local ordering only if measured benefit exceeds CPU cost. LLM receives original note plus compact candidate code/title and relevant details. It distinguishes current diagnosis, history, negation, uncertainty, specificity and unspecified codes; output is bounded and validated. A retrieved shortlist can miss the gold code: diagnose recall before prompt changes. If needed, try a bounded search refinement, not an unrestricted agent loop.

## Proposed runtime sequence and failure handling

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

## Local hardware versus grading

![Hardware acceleration and CPU portability](diagrams/hardware-acceleration.svg)

The local OpenVINO runtime detected CPU, GPU and NPU devices. CPU inference passed. An optional NPU compilation probe rejected the FP32 precision setting. The supported inference path uses CPU. Docker includes the model weights and uses CPU explicitly.

## Verification and open risks

- Main risk: low candidate recall on abbreviations, multilingual notes, excluded conditions and unseen chapters.
- Other risks: unsupported specificity; title-only corpus; API rate limits; licensing; dependency wheels on Python 3.14; model download at runtime; wrong model/index mapping; prompt injection in notes; incomplete outputs at cap; logger leakage.
- Test these with independent cases, mock failures, clean clone and CPU runtime. No accuracy or latency claims until measured. See [plan](plan.md) and [discussions](discussions.md).
