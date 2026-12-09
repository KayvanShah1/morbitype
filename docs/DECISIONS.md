# Morbitype decisions

## 2026-12-09 21:57 IST — Use a versioned DuckDB build artifact

- **Commit reference** `345d222` is the parent of the implementation commit carrying this entry.
- **Decision** Pin DuckDB 2.0.1 and keep Python 3.14. Import the supplied taxonomy into the root package’s DuckDB schema and keep HTTPX in the build package. Materialize the lexical corpus for DuckDB FTS on demand.
- **Options** A separate normalized JSONL and lexical index, or one DuckDB artifact with a title-only import and resumable enrichment.
- **Evidence** CPython 3.14.6 installed the locked dependencies on Windows. The import verified 18,375 unique codes and 18,375 unique URIs across chapters 01–26. The installed FTS extension built an index over the full title-only corpus.
- **Revisit** Verify Linux offline extension packaging with the inference CLI and compare title-only and enriched recall before finalizing corpus text.

## 2026-12-09 21:57 IST — Join WHO data by release-qualified MMS URI

- **Commit reference** Same implementation commit, parent `345d222`.
- **Decision** Use WHO v2 MMS entities for English release 2026-01. Preserve source URI suffixes, store local raw responses and failures with timestamps, follow ancestors, and use the supplied taxonomy as the only code allowlist. Keep exclusions, deprecated terms and cross-references out of positive lexical text.
- **Options** Code lookup plus failure-specific heuristics, Foundation endpoint requests, or pinned MMS URI requests with the existing OAuth credentials.
- **Evidence** Live responses showed localized JSON-LD labels, ancestor blocks with empty codes, residual entity suffixes and optional cross-references. Seven requested entities plus ancestors produced 22 fetched entities, including nine supplied categories. The sample resolved all fetched parent links and verified one coded residual edge, an uncoded block edge and exclusion handling.
- **Revisit** Recheck the treatment of synonyms and definitions after lexical evaluation and confirm distribution terms before packaging the local enriched artifact.
