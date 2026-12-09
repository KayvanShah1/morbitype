# DuckDB 2.0 — knowledge base and retrieval design

Morbitype uses DuckDB 2.0.1 as its persistent knowledge base. Taxonomy ingestion, WHO enrichment and FTS snapshots are implemented. Native exact cosine is the selected dense retrieval approach. FAISS is optional pending measurement, and VSS is deferred. The Q&A below preserves the original architecture discussion. [Current architecture](architecture.md) · [Implementation plan](plan.md) · [Assessment brief](../BRIEF.md)

## Implemented schema and FTS

`categories.code` is the prediction allowlist and stable join key for the embedding table. The release-qualified `categories.uri` joins to `who_entities.uri`. `hierarchy` uses WHO's parent declarations, including uncoded blocks, and WHO's child declarations remain available in the entity records. `who_terms` separates positive labels from exclusions and cross-references. `kb_manifest` pins schema, release, language, API version and supplied input fingerprint.

Build the index from `search_content` and query the materialized `search_documents` table. The build uses Porter stemming, English stopwords and a Unicode alphanumeric token pattern. On the supplied title-only corpus, preserving digits made exact-title queries for type 1 and type 2 diabetes rank their matching codes above the other code. Offline FTS loading was verified on Windows and in the Linux image. [Build commands](../../data_integration/README.md)

```sql
WITH scored AS MATERIALIZED (
    SELECT code, title, fts_main_search_documents.match_bm25(code, ?) AS score
    FROM search_documents
)
SELECT code, title, score
FROM scored
WHERE score IS NOT NULL
ORDER BY score DESC, code
LIMIT 50;
```

## Implemented embedding schema

`embeddings` stores one normalized `FLOAT[384]` vector per supplied category. `embedding_manifest` binds the vectors to the ordered search corpus fingerprint and pinned model files, revision, prefixes, pooling, maximum length and precision. Runtime validates completeness, finite elements and unit norms. Optional vector tables are added by the embedding command, so existing lexical artifacts remain usable.

Semantic search uses native exact cosine. Equal-weight RRF combines the first 50 lexical and semantic codes with k=60. Both model loading and failed inference retain lexical fallback. Evaluation keeps requested modes explicit and fails if dense inference cannot run. [SQL implementation](../../src/morbitype/sql/embeddings.sql.jinja) · [Measured results](plan.md#building-and-evaluating-embeddings)

## Historical Q&A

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


### What was the original schema proposal?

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

The selection is recorded in [DECISIONS.md](../DECISIONS.md). Implementation evidence for the schema and FTS is recorded at the top of this document. Prediction and dense retrieval benchmarks remain pending.

## Q5. Would FAISS on top of DuckDB be better?

DuckDB 2.0 is now the user-selected persistent knowledge base. FAISS is not necessarily a competing database: it can be an interchangeable in-memory dense-search accelerator over the same stored vectors. Native DuckDB exact cosine is the proposed default; FAISS is optional pending a small benchmark. Defer VSS for now. None of these performance assumptions has been measured on Morbitype.

### Three architectural options

![Three retrieval architectures: DuckDB native, DuckDB with FAISS and DuckDB with VSS](diagrams/duckdb-faiss-vss-options.svg)

```mermaid
flowchart LR
    subgraph A["A — DuckDB only"]
        direction TB
        A0["Taxonomy, hierarchy and embeddings"] --> A1["FTS / BM25"]
        A0 --> A2["Native exact cosine"]
        A1 --> A3["SQL RRF"]
        A2 --> A3
    end
    subgraph B["B — DuckDB + FAISS"]
        direction TB
        B0["DuckDB — persistent source of truth"] --> B1["DuckDB FTS"]
        B0 --> B2["FAISS IndexFlatIP + IDMap"]
        B1 --> B3["RRF"]
        B2 --> B3
    end
    subgraph C["C — DuckDB + VSS"]
        direction TB
        C0["Taxonomy, hierarchy and embeddings"] --> C1["FTS / BM25"]
        C0 --> C2["VSS / HNSW"]
        C1 --> C3["SQL RRF"]
        C2 --> C3
    end
    A3 --> R["Shared clinical ranking, fallback and validation"]
    B3 --> R
    C3 --> R
```

- **Option A — DuckDB only:** unified storage, lexical search, exact dense search and SQL fusion; minimum dependencies.
- **Option B — DuckDB + FAISS:** DuckDB persists taxonomy, relationships, vectors and metadata. FAISS provides specialized CPU vector search over an in-memory index, built from DuckDB at startup.
- **Option C — DuckDB + VSS:** integrated HNSW approximate search. Adds an extension and an index lifecycle; persistent HNSW is experimental as noted in Q2.

| Feature | DuckDB native | DuckDB + FAISS | DuckDB + VSS |
|---|---|---|---|
| Dense search | Exact scan | Exact IndexFlatIP or optional ANN index | Approximate HNSW |
| Optimization | SQL execution | Specialized vector library, batched search | Graph-based ANN |
| Additional dense dependency | None | faiss-cpu | VSS extension |
| Index persistence | Not needed for exact scan | Optional separate file; not needed here | Experimental for HNSW |
| Metadata filtering | SQL | Application integration / supported index filters | SQL subject to optimizer and index plan |
| Hierarchy, lexical search, evaluation | DuckDB | DuckDB | DuckDB |
| Deployment complexity | Lowest proposed | Additional native library and memory | Matching extension and index lifecycle |

FAISS IndexFlatIP performs exhaustive inner-product search. For L2-normalized vectors this corresponds to cosine similarity. With identical embeddings and search constraints, DuckDB exact cosine and FAISS exact inner product should yield essentially the same ranks, subject to ties and floating-point precision. FAISS does not improve clinical reasoning or inherently improve recall over another exact search implementation. Its potential advantage is latency or batch throughput.

### Can we avoid persisting a separate FAISS index?

Yes. Persist one licensed corpus and vector snapshot in DuckDB, then construct the FAISS index once per process on startup. The supplied MMS list remains authoritative for valid diagnostic codes. DuckDB is the persistent serving source of truth; FAISS is derived state, never a second authoritative store.

For one vector per code, extend the proposed category schema with a stable nonnegative unique BIGINT vector_id. Populate it deterministically during the build (for example, sorted canonical codes within the versioned corpus); never assign it on each unordered query. For multiple representations, keep vector_id and code in a separate embeddings table with unique representation identifiers. Record the corpus version, model revision, dimension, normalization and vector-to-code mapping in the database manifest.

```sql
-- Include this column in the initial schema (before population):
-- vector_id BIGINT NOT NULL UNIQUE
-- Each non-null embedding must map to exactly one stable vector_id.
SELECT vector_id, code, embedding
FROM icd11_categories
WHERE embedding IS NOT NULL
ORDER BY vector_id;
```

Illustrative startup code (not executed; verify client, FAISS wheels and imports in the selected Python environment):

```python
import duckdb
import faiss
import numpy as np

conn = duckdb.connect("artifacts/icd11.duckdb", read_only=True)

rows = conn.execute("""
    SELECT vector_id, embedding
    FROM icd11_categories
    WHERE embedding IS NOT NULL
    ORDER BY vector_id
""").fetchall()

if not rows:
    raise ValueError("No embeddings available")

ids = np.asarray([row[0] for row in rows], dtype=np.int64)
vectors = np.ascontiguousarray([row[1] for row in rows], dtype=np.float32)

if vectors.ndim != 2 or vectors.shape[1] != 384:
    raise ValueError("Unexpected embedding dimensions")
if not np.isfinite(vectors).all() or np.any(np.linalg.norm(vectors, axis=1) == 0):
    raise ValueError("Invalid embeddings")
if len(np.unique(ids)) != len(ids) or np.any(ids < 0):
    raise ValueError("Invalid vector IDs")

faiss.normalize_L2(vectors)
index = faiss.IndexIDMap(faiss.IndexFlatIP(vectors.shape[1]))
index.add_with_ids(vectors, ids)


def dense_search(query_embedding, top_k=50):
    query = np.ascontiguousarray(np.asarray(query_embedding, dtype=np.float32).reshape(1, -1))
    if query.shape[1] != vectors.shape[1] or not np.isfinite(query).all():
        raise ValueError("Invalid query embedding")
    if np.linalg.norm(query) == 0:
        raise ValueError("Zero query embedding")
    faiss.normalize_L2(query)
    scores, vector_ids = index.search(query, min(top_k, index.ntotal))
    return [(int(i), float(s)) for i, s in zip(vector_ids[0], scores[0]) if i >= 0]
```

Look up returned vector IDs in DuckDB to recover codes and metadata. Preserve scores/rank when joining; SQL IN does not guarantee result ordering. Deduplicate codes before RRF if multiple vectors per category are used. Keep query encoder identical across backends. Load FTS from the packaged local extension directory; no runtime extension download. FAISS index initialization may fall back to native cosine if the dependency, vector manifest or allocation fails; if embeddings themselves are invalid, use lexical retrieval instead. Do not reuse a stale FAISS index after changing the corpus. Avoid extra persistent index files or code-mapping JSON. Release temporary fetch/NumPy buffers when no longer needed; index memory is additional to DuckDB storage and model memory.

### When would FAISS become useful?

For 18,375 categories, one 384-dimensional float32 vector per code occupies about 26.9 MiB before database overhead. The general formula is category_count × vectors_per_category × dimension × 4 bytes. The conversation's interactive estimator is represented here as a static table for reproducible documentation.

| Vectors per code | Total vectors | 384 dims | 768 dims | 1024 dims |
|---:|---:|---:|---:|---:|
| 1 | 18,375 | 26.9 MiB | 53.8 MiB | 71.8 MiB |
| 5 | 91,875 | 134.6 MiB | 269.2 MiB | 358.9 MiB |
| 10 | 183,750 | 269.2 MiB | 538.3 MiB | 717.8 MiB |
| 50 | 918,750 | 1.31 GiB | 2.63 GiB | 3.50 GiB |

Separate representations for titles, synonyms, definitions, inclusion terms, abbreviations and multilingual text are possible but not required. Larger corpora and batches make a specialized search engine more attractive; exact FAISS still scales linearly with vector count. These figures exclude additional copies, index metadata, Python objects and model weights. Prefer one vector per code until retrieval failure analysis justifies more.

### How should the software support both backends?

![Interchangeable vector retrieval interface](diagrams/duckdb-vector-retriever-interface.svg)

```mermaid
classDiagram
    class VectorRetriever {
        <<interface>>
        +search(query, top_k)
    }
    class DuckDBVectorRetriever {
        +search(query, top_k)
    }
    class FAISSVectorRetriever {
        +load_from_duckdb()
        +search(query, top_k)
    }
    class HybridRetriever {
        +lexical_search()
        +semantic_search()
        +fuse_rankings()
    }
    class DuckDBKnowledgeBase {
        +get_code_details()
        +get_related_codes()
        +validate_codes()
    }
    VectorRetriever <|.. DuckDBVectorRetriever
    VectorRetriever <|.. FAISSVectorRetriever
    HybridRetriever --> VectorRetriever
    HybridRetriever --> DuckDBKnowledgeBase
    FAISSVectorRetriever --> DuckDBKnowledgeBase
    DuckDBVectorRetriever --> DuckDBKnowledgeBase
```

A small common search contract can return ordered candidates with stable code IDs, score and rank. Keep one hybrid retrieval, RRF, clinical ranking and validation path. For DuckDB-native retrieval, SQL RRF is convenient; for FAISS, pass the returned IDs/ranks into SQL or use the same small fusion routine for both. Do not implement two independent pipelines.

```dotenv
# Default
VECTOR_BACKEND=duckdb
# Optional benchmark / acceleration:
# VECTOR_BACKEND=faiss
```

A Python protocol or two functions with a shared signature are enough; do not build an abstraction framework before the native path works. FAISS is an optional dependency, not a mandatory import on the native path.

### What is the current recommendation?

| Component | Direction |
|---|---|
| Persistent knowledge base | DuckDB 2.0 (user selected) |
| Lexical retrieval | DuckDB FTS |
| Default dense retrieval | Native exact cosine |
| Optional dense acceleration | FAISS IndexFlatIP + IndexIDMap, built at startup |
| ANN / VSS | Deferred |
| Fusion | Shared RRF, SQL when convenient |
| Hierarchy and tools | DuckDB SQL |
| Embeddings | Multilingual E5 Small |
| Model acceleration | OpenVINO, CPU grading / optional local NPU |

Timebox a small comparison, not a full ablation study. Use the same frozen corpus, model revision, query embeddings, top-k and thread limits. Compare startup time, warm p50/p95 and batch throughput, peak RSS, exact top-k overlap (with explicit tie handling), gold recall@10/20/50, official scorer top-1/top-3, offline build and run. Separate encoder time from search time. Use the 60 dev notes for the quick comparison and the independent cases for generalisation. Test the 8-CPU / 16-GB grading profile. Do not migrate just for a marginal improvement; retain native exact if it is fast enough. No measured winner yet.

## Official references

- [DuckDB release calendar](https://duckdb.org/release_calendar) and [2.0.1 release](https://duckdb.org/2026/11/20/announcing-duckdb-201).
- [FTS extension](https://duckdb.org/docs/stable/core_extensions/full_text_search).
- [Array functions](https://duckdb.org/docs/current/sql/functions/array).
- [VSS extension (2.0)](https://duckdb.org/docs/2.0/core_extensions/vss).
- [DuckDB text analytics example](https://duckdb.org/2025/06/13/text-analytics).
- [FAISS indexes](https://github.com/facebookresearch/faiss/wiki/Faiss-indexes) and [metric types and distances](https://github.com/facebookresearch/faiss/wiki/MetricType-and-distances).

Windows and Linux Docker runs verified offline FTS, OpenVINO CPU inference and native exact cosine. The Docker build packages revision-pinned model files and title-only vectors. See the current [lexical results](plan.md#lexical-baseline-results) and [semantic/hybrid results](plan.md#building-and-evaluating-embeddings).

The clinical ranking increment preserves the existing snapshots and vectors. Typed candidates retain BM25 and native cosine scores/ranks. Weighted RRF remains available alongside a lexical-preserving union. Candidate definitions, terms, hierarchy and specificity flags are fetched in one bound query from the existing schema. [Current implementation and measurements](clinical-ranking.md)
