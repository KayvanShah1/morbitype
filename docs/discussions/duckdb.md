# DuckDB 2.0 — retrieval and knowledge-base alternatives

**Status:** discussion / proposed alternative, 2026-12-09. Not selected or implemented. No benchmark has been run. [Assessment brief](../BRIEF.md) remains authoritative. See [architecture](architecture.md), [discussions](discussions.md) and [plan](plan.md).

This document preserves the two questions raised during design discussions and the engineering reasoning behind the answers. DuckDB 2.0 LTS was released on October 21, 2026; the official release page also lists 2.0.1. Pin and test the actual Python client and matching extension binaries rather than assuming the engine and client have identical version numbers.

## Q1. Is DuckDB 2.0 useful here?

**Yes, as an alternative embedded knowledge store and retrieval engine.** It could consolidate taxonomy, hierarchy, lexical retrieval, exact semantic retrieval, rank fusion and evaluation queries into one database. The embedding model and clinical decision logic would remain separate. It is not necessary to adopt DuckDB 2.0-specific features to achieve this design.


| Capability | DuckDB option | Relevance |
|---|---|---|
| Data ingestion | JSON, nested types, SQL transforms | Normalize WHO responses; retain provenance |
| Taxonomy storage | Persistent tables, lists, JSON | Store titles, synonyms, definitions and metadata |
| Hierarchy | Relationship table + recursive CTE | Parent, child, sibling and ancestor lookups |
| Lexical retrieval | FTS extension, BM25 | Candidate generation |
| Dense retrieval | Fixed-size FLOAT arrays and cosine functions | Exact scan without extra extension |
| ANN retrieval | Optional VSS extension, HNSW | Consider only when scale or latency warrants |
| Fusion | SQL rank windows and aggregation | RRF across lexical and semantic candidates |
| Evaluation | SQL joins and aggregates | Recall, latency and error analysis; official scorer unchanged |
| Embeddings and clinical ranking | External local encoder / optional LLM | DuckDB does not replace these |

### DuckDB could replace FAISS and BM25S

![Side-by-side comparison of the existing proposed architecture and the DuckDB alternative](diagrams/duckdb-replace-faiss-bm25s.svg)

*Left: separate storage, indexes and retrieval libraries. Right: a single persistent knowledge base and retrieval engine.*

DuckDB supports BM25 through its [FTS extension](https://duckdb.org/docs/stable/core_extensions/full_text_search) and vector similarity through [native array functions](https://duckdb.org/docs/current/sql/functions/array) and the optional [VSS extension](https://duckdb.org/docs/2.0/core_extensions/vss). This alternative would consolidate the taxonomy, hierarchy, FTS/BM25, exact vector search and SQL rank fusion, leaving the embedding encoder and clinical ranking model separate.

```mermaid
flowchart LR
    subgraph Existing["Existing proposed architecture"]
        direction TB
        W1["WHO data"] --> J["JSONL corpus"]
        J --> B["BM25S"]
        J --> F["FAISS"]
        B --> R["Python RRF"]
        F --> R
        R --> L1["LLM ranking"]
    end
    subgraph Alternative["DuckDB alternative"]
        direction TB
        W2["WHO data"] --> DB[("DuckDB 2.0<br/>Taxonomy + hierarchy<br/>FTS / BM25<br/>Exact vector search<br/>SQL rank fusion")]
        DB --> L2["LLM ranking"]
    end
```

The simpler side-by-side diagram above reconstructs the original conversation illustration, with the same component labels and grouping. The expanded comparison below retains the additional validation and fallback detail from the later design.

![Separate retrieval components versus DuckDB](diagrams/duckdb-alternatives.svg)

```mermaid
flowchart LR
  subgraph A["Existing proposal"]
    W1["WHO and supplied MMS"] --> J["Normalized JSONL"]
    J --> B["BM25S"]
    J --> F["FAISS exact"]
    B --> R["Python RRF"]
    F --> R
  end
  subgraph B2["DuckDB alternative"]
    W2["WHO and supplied MMS"] --> DB[("DuckDB taxonomy + hierarchy")]
    DB --> L["FTS BM25"]
    DB --> V["Native array cosine"]
    L --> S["SQL RRF"]
    V --> S
  end
  R --> P["Local ranking / optional LLM"]
  S --> P
  P --> O["Validate and emit JSONL"]
```


### How would the schema look?

Initial design: one category per valid supplied MMS code, with a separate table for relationships and a model/corpus manifest. Keep raw WHO input and normalized export if permitted for reproducibility; a DuckDB artifact replaces the need for separate serving indexes and code-row mappings, not the source of truth.

```sql
CREATE TABLE icd11_categories (
    code VARCHAR PRIMARY KEY,
    uri VARCHAR,
    title VARCHAR NOT NULL,
    chapter VARCHAR,
    definition VARCHAR,
    synonyms VARCHAR[],
    index_terms VARCHAR[],
    inclusions VARCHAR[],
    exclusions VARCHAR[],
    leaf BOOLEAN,
    residual BOOLEAN,
    depth INTEGER,
    search_text VARCHAR NOT NULL,
    embedding FLOAT[384]
);

CREATE TABLE icd11_relationships (
    parent_code VARCHAR NOT NULL,
    child_code VARCHAR NOT NULL,
    PRIMARY KEY (parent_code, child_code)
);
```

A separate entity/relationship table keyed by URI may be needed for uncoded hierarchy nodes. The supplied MMS file remains the output allowlist. Do not infer relationships solely from code prefixes. Keep exclusions as ranking metadata, not positive search terms. If multiple vectors per code are needed, introduce an embedding table keyed by code and representation ID, and deduplicate before fusion.

Suggested artifact: `artifacts/icd11.duckdb` plus encoder weights, model revision, corpus fingerprint, normalization/pooling/prefix rules, extension versions and licence/provenance manifest. Store licensed content only. No runtime WHO requests.

### How would lexical retrieval work?

FTS indexes the searchable text and provides BM25. Install the matching binary at image build time; load it before querying at runtime. The SQL below is a proposed starting point, not executed code.

```sql
-- Build stage, with network access:
INSTALL fts;
LOAD fts;

-- Build after corpus population:
PRAGMA create_fts_index(
    'icd11_categories', 'code', 'search_text',
    stemmer = 'none', stopwords = 'none',
    ignore = '[^[:alnum:]]+', strip_accents = 0
);

-- Runtime: LOAD fts from the preinstalled extension directory.
-- Bind the clinical query as a parameter.
SELECT code, title,
       fts_main_icd11_categories.match_bm25(code, ?) AS score
FROM icd11_categories
WHERE score IS NOT NULL
ORDER BY score DESC, code
LIMIT 50;
```

The default FTS tokenizer can discard numbers and non-ASCII letters; disabling stemming/stopword removal alone does not solve that. The example regex is a tentative alphanumeric starting point, not a Unicode guarantee. Test actual tokenization on ICD codes, HbA1c, type 2 diabetes, accents, abbreviations and non-Latin scripts. Use Unicode-aware preprocessing or another lexical backend if necessary. Preserve original text; use E5 for cross-language retrieval. FTS indexing must reflect the corpus snapshot: rebuild after updates or explicitly verify supported incremental-index behavior in the pinned version.

### How would semantic retrieval work without VSS?

DuckDB already exposes exact array cosine functions. No vector extension is needed.

```sql
SELECT code, title,
       array_cosine_similarity(embedding, ?::FLOAT[384]) AS score
FROM icd11_categories
WHERE embedding IS NOT NULL
ORDER BY score DESC, code
LIMIT 50;
```

Bind the query vector generated by the same pinned multilingual E5 small encoder, with correct query/passage prefixes, truncation, pooling and normalization. Validate dimensions, finite values, nonzero norm and absence of null elements when building. With 18,375 categories and 384-dimensional float32 vectors, the raw vector payload is about 26.9 MiB (not total database or process memory). Exact retrieval evaluates all vectors and avoids ANN recall loss.

### Can hybrid fusion be SQL-only?

Yes. Starting with equal-weight RRF and k=60, rank each retrieval result and sum reciprocal ranks across code IDs. This is an executable-shaped example with two bound parameters (query text and query embedding); it has not been run.

```sql
WITH lexical_scores AS (
    SELECT code, fts_main_icd11_categories.match_bm25(code, ?) AS score
    FROM icd11_categories
    WHERE score IS NOT NULL
    ORDER BY score DESC, code
    LIMIT 50
), dense_scores AS (
    SELECT code, array_cosine_similarity(embedding, ?::FLOAT[384]) AS score
    FROM icd11_categories
    WHERE embedding IS NOT NULL
    ORDER BY score DESC, code
    LIMIT 50
), lexical AS (
    SELECT code, row_number() OVER (ORDER BY score DESC, code) AS r
    FROM lexical_scores
), dense AS (
    SELECT code, row_number() OVER (ORDER BY score DESC, code) AS r
    FROM dense_scores
), contributions AS (
    SELECT code, 1.0 / (60 + r) AS weight FROM lexical
    UNION ALL
    SELECT code, 1.0 / (60 + r) AS weight FROM dense
), fused AS (
    SELECT code, sum(weight) AS rrf_score
    FROM contributions
    GROUP BY code
)
SELECT c.code, c.title, f.rrf_score
FROM fused f JOIN icd11_categories c USING (code)
ORDER BY f.rrf_score DESC, c.code
LIMIT 30;
```

RRF is rank fusion, not a clinical reranker or calibrated confidence. Check candidate recall before adding LLM ranking. Query and ranking parameters are hypotheses.

### How would hierarchy tools work?

```sql
WITH RECURSIVE descendants(code) AS (
    SELECT child_code FROM icd11_relationships WHERE parent_code = ?
    UNION
    SELECT r.child_code
    FROM icd11_relationships r
    JOIN descendants d ON r.parent_code = d.code
)
SELECT c.code, c.title
FROM descendants d JOIN icd11_categories c USING (code)
ORDER BY c.code;
```

Expose plain local functions: search_icd11, get_code_details, get_children, get_ancestors, get_siblings and validate_codes. Include uncoded intermediate nodes via URI relationships if required. Use hierarchy to inspect specificity, not to force a child code. The model may propose up to three supported candidates; deterministic validation and fallback remain unchanged.

## Q2. What about the VSS extension?

VSS is DuckDB's experimental vector similarity indexing extension. It uses HNSW (hierarchical navigable small world) for approximate nearest-neighbor retrieval on fixed-size arrays. It is not the same thing as native array similarity, and does not generate embeddings.

![Exact scanning versus HNSW](diagrams/duckdb-exact-vs-vss.svg)

```mermaid
flowchart TD
  Q["Normalized query embedding"] --> E["Exact native cosine scan"]
  Q --> H["Optional VSS HNSW graph"]
  E --> T["Exact nearest neighbors"]
  H --> A["Approximate nearest neighbors"]
  A --> M["Compare overlap and gold recall"]
  T --> M
  M --> D{"Meaningful speedup without unacceptable loss?"}
  D -->|No| X["Keep exact search"]
  D -->|Yes| Y["Consider VSS with offline fallback"]
```

| Aspect | Native exact | VSS / HNSW |
|---|---|---|
| Method | Evaluate every vector | Navigate graph, approximate |
| Recall | Exact nearest neighbors | May miss exact neighbors |
| Index | None | Additional build and memory |
| Persistence | Standard database | Experimental HNSW persistence |
| Complexity | O(N × d) distance work | Often sublinear search in practice; not guaranteed |
| Deployment | DuckDB alone for dense search | Matching VSS binary and index lifecycle |
| Morbitype | Proposed initial DuckDB path | Optional acceleration after measurement |

### How to use VSS?

Install at build time and load locally. For the safest trial, use an in-memory copy of vectors to avoid experimental persistent indexes. This consumes startup time and RAM. The examples assume the pinned extension supports these settings.

```sql
-- Build stage:
INSTALL vss;
-- Runtime, no download:
LOAD vss;

-- Optional benchmark in memory, not a production requirement.
ATTACH ':memory:' AS trial;
CREATE TABLE trial.vectors AS
SELECT code, embedding
FROM icd11_categories WHERE embedding IS NOT NULL;

CREATE INDEX icd11_vector_idx
ON trial.vectors USING HNSW (embedding)
WITH (metric = 'cosine', ef_construction = 128, ef_search = 64, M = 16);

-- Bind the vector; inspect EXPLAIN for HNSW_INDEX_SCAN.
SELECT code,
       array_cosine_distance(embedding, ?::FLOAT[384]) AS distance
FROM trial.vectors
ORDER BY distance ASC
LIMIT 50;
```

Cosine distance sorts ascending; cosine similarity sorts descending. Keep the index-compatible ORDER BY + LIMIT shape, and check actual query plans, since casts, filters, joins and secondary sorting can change the plan. For deterministic downstream ties, sort the returned candidates separately. Tune search effort only against measured recall and runtime.

### What about persistence?

For a disk-backed HNSW index, DuckDB documentation describes an experimental setting:

```sql
SET hnsw_enable_experimental_persistence = true;
```

Do not enable it by default. The documented limitations include recovery and index-memory accounting; HNSW memory may not be covered by the normal DuckDB memory limit. A static read-only taxonomy reduces mutation risk but does not remove compatibility, startup or persistence risk. Keep an exact query path even if VSS is tested. To benchmark exact results independently, query a non-indexed table or verify the plan does not use HNSW. Never require runtime network installation of VSS.

### When does VSS become interesting?

| Illustrative representations per category | Vectors | Raw float32 payload, 384 dims |
|---:|---:|---:|
| 1 | 18,375 | 26.9 MiB |
| 5 | 91,875 | 134.6 MiB |
| 10 | 183,750 | 269.2 MiB |
| 50 | 918,750 | 1.31 GiB |

Figures exclude graph overhead, model memory, metadata, temporary allocations and database overhead. These are scale illustrations, not actual corpus measurements. At one vector per category, native exact search is the first DuckDB experiment. If title/synonym/multilingual representations multiply, benchmark VSS versus exact before selecting it.

## Q3. What would a unified DuckDB architecture look like?

![DuckDB pipeline](diagrams/duckdb-pipeline.svg)

```mermaid
flowchart TD
  subgraph Build["Offline ingestion / image build"]
    W["WHO API + supplied MMS"] --> N["Normalize, enrich, validate"]
    N --> D[("DuckDB taxonomy and relationships")]
    N --> E["E5 encoder"]
    E --> D
    D --> F["FTS index"]
    D --> X["Stored float arrays"]
  end
  subgraph Runtime["CPU grading"]
    I["Clinical note"] --> Q["Full / diagnosis-focused text"]
    Q --> L["FTS BM25"]
    Q --> M["Same pinned E5"]
    M --> S["Exact cosine or optional VSS"]
    F --> L
    X --> S
    L --> R["SQL RRF"]
    S --> R
    R --> C["Local ranking"]
    C --> G{"Allowed model and budget?"}
    G -->|Yes| A["LLM clinical ranking"]
    G -->|No| V["Validate local codes"]
    A -->|Valid or fallback| V
    V --> O["Incremental JSONL"]
  end
```

| Concern | DuckDB + FTS + exact | FAISS + BM25S | Chroma |
|---|---|---|---|
| Storage | Unified SQL database | Corpus and separate indexes | Local persistent collection |
| Dense retrieval | Exact native scan | Exact IndexFlatIP | Usually ANN, config dependent |
| Lexical retrieval | FTS extension | Explicit BM25S | Verify available lexical/sparse API; filtering is not BM25 |
| Hierarchy | Recursive SQL | Python relationships | Application-managed |
| Portability | Pin engine/client + extensions | Pin libraries and artifacts | Pin client and persistence format |
| Main risk | FTS tokenization and binary packaging | Multiple artifact consistency | Extra abstraction and deployment footprint |

DuckDB is familiar from the Vivi and data-platform projects. That is a reason to consider it, not evidence that its retrieval is better. FAISS/BM25S remain valid alternatives; do not maintain two full pipelines just to show more tools.

## Q4. What should Codex do with this alternative?

If retrieval work has not already progressed, timebox a small DuckDB spike: load the title-only corpus, create FTS, produce valid JSONL, run the official scorer and check offline extension availability. If embeddings already exist, reuse exactly the same vectors and evaluate native SQL cosine. Compare recall@10/20/50, top-1/top-3, cold/warm latency, peak memory, coverage and clean Docker portability. If the existing baseline works, only switch for an actual benefit; no compulsory migration. VSS is a deferred optimization, not a submission requirement.

Packaging: use a pinned DuckDB client/engine version, preinstall FTS (and VSS only if needed) for the Linux image architecture and service user's extension directory, verify local LOAD without network, disable implicit extension installation/autoload where appropriate after explicit loading, and keep database/model artifacts available from a clean clone. Keep a local fallback even when an extension fails to load, such as simple title search and native dense retrieval if available. The runtime constraints remain 8 CPUs, 16 GB, 300 notes / 60 minutes, $1 total API spend and only allowed OpenAI/Anthropic APIs via HTTPS_PROXY. Do not introduce a database service.

**Decision status:** proposed DuckDB + FTS + exact as an alternative, VSS optional. Record a real choice in DECISIONS.md only after implementation evidence. No SQL was executed, no compatibility or performance was benchmarked, and no existing dependency or architecture was replaced by this document.

## Official references

- [DuckDB release calendar](https://duckdb.org/release_calendar) and [2.0.1 release](https://duckdb.org/2026/11/20/announcing-duckdb-201).
- [FTS extension](https://duckdb.org/docs/stable/core_extensions/full_text_search).
- [Array functions](https://duckdb.org/docs/current/sql/functions/array).
- [VSS extension (2.0)](https://duckdb.org/docs/2.0/core_extensions/vss).
- [DuckDB text analytics example](https://duckdb.org/2025/06/13/text-analytics).

Public search results confirmed release, FTS/BM25, native cosine and experimental VSS support; direct 2.0 extension page retrieval was unavailable in the documentation session. Verify full pinned-version syntax and settings before implementation.
