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

## 2026-12-09 22:04 IST — Use authoritative parent edges and preserve numeric search terms

- **Commit reference** `e5d1e2d` is the prior implementation milestone and parent of the commit carrying this entry.
- **Decision** Derive hierarchy from each entity's parent field, retain the raw child declarations and reject cycles across fetched and cached entities. Stop queued WHO requests after fatal authentication or rate-limit errors. Preserve Unicode letters and numbers in the FTS token pattern.
- **Options** Merge both WHO link directions into the same serving view or use one authoritative direction. Use the default FTS analyzer or supply an alphanumeric pattern.
- **Evidence** Fresh-context review reproduced cyclic links, repeated requests and an unrecorded initial token failure. It also found that default FTS gave identical scores to `5A10` and `5A11` for exact type 1 and type 2 diabetes queries. With the revised analyzer, each matching code outranked the other. The full live run enriched 18,375 categories with zero failures. All 19,190 entities were reachable from the release root along 19,189 edges, and the inverse WHO child lists confirmed every edge. The enriched artifact resumed without network access.
- **Revisit** Compare the two snapshots on the official dev split. The enriched smoke query for type 2 diabetes mellitus still gave `5A13` a higher score than the exact-title code `5A11`, which motivates measuring the effect of added search fields.

## 2026-12-09 22:04 IST — Retain Python 3.14 for the data phase

- **Commit reference** Same verification commit, parent `e5d1e2d`.
- **Decision** Retain the current Python 3.14 requirement and keep ML dependencies out of the knowledge-base build.
- **Options** Downgrade the workspace preemptively, install the full ML stack now, or verify binary-only resolution and defer model execution.
- **Evidence** `uv pip compile` with binary-only resolution succeeded for CPython 3.14 on Windows x86-64 and Linux x86-64 with glibc 2.28. Candidate packages included DuckDB 2.0.1, PyTorch 2.12.0+cpu, sentence-transformers 6.3.0, SentencePiece 0.2.3, OpenVINO 2026.5.1 and FAISS CPU 1.16.1. The actual ingestion workspace installed and ran on CPython 3.14.6.
- **Revisit** Build the Linux CPU environment and perform a pinned E5 model import and encoding smoke test when embeddings are scheduled.

## 2026-12-09 22:08 IST — Upgrade existing artifacts without refetching WHO

- **Commit reference** Same verification commit, parent `e5d1e2d`.
- **Decision** Upgrade a matching v1 artifact in place, validate its stored hierarchy and discard its superseded FTS index. Preserve each successful WHO response as part of the release snapshot.
- **Options** Refetch into a fresh database, keep old snapshots usable as-is, or migrate compatible snapshots transactionally.
- **Evidence** Follow-up review reproduced an old artifact reporting obsolete FTS as current. The v1-to-v2 migration preserved all 18,375 enriched categories and rebuilt FTS offline. A cyclic test artifact caused the migration to roll back. A concurrent retry regression also verified that the failure ledger identifies the request that triggered rate limiting.
- **Revisit** Add targeted metadata refresh only if an upstream correction requires it.

## 2026-12-09 22:40 IST — Give data integration its own settings

- **Commit reference** `cd7d9f0` is the parent of the refactor commit carrying this entry.
- **Decision** Reuse the shared Pydantic settings base. Let the build package own WHO credentials, default knowledge-base paths and artifact directory creation. Keep SQL coverage reporting separate from argument parsing.
- **Options** Keep WHO and build paths in the shared settings and CLI, or put build configuration beside the WHO client while reusing the existing environment settings.
- **Evidence** Tests verified nested WHO environment variables, masked secrets, directory creation, and explicit CLI paths with an unusable configured artifact directory.
- **Revisit** Give the prediction CLI its own runtime artifact path when it is implemented.

## 2026-12-09 22:45 IST — Package DuckDB queries as Jinja templates

- **Commit reference** `5da8744` is the parent of the commit carrying this entry.
- **Decision** Place the schema and FTS statements in the root package and the ingestion and reporting statements in the build package. Use Jinja to name statements and reuse SQL fragments. Keep record values bound through DuckDB.
- **Options** Keep SQL inline, ship one file per statement, or group related statements into package-local Jinja files.
- **Evidence** All 13 tests passed, including v1 migration, enrichment resume and FTS. Both wheels included their templates. An isolated wheel install ran `init`, `index` and `status` on the supplied 18,375-category taxonomy.
- **Revisit** Keep new retrieval queries with their owning package when the prediction CLI is added.

## 2026-12-09 23:04 IST — Focus BM25 queries on clinical assessments

- **Commit reference** `8b0d651` is the parent of the commit carrying this first prediction baseline.
- **Decision** Prefer explicit diagnosis text or the latest two clinician turns, fall back to the full note if the focused query has no hits, and use the supplied general examination code when lexical search finds no candidate.
- **Options** Search the full note, an explicit diagnosis section, recent clinician turns, or an arbitrary text tail. Keep the same FTS artifact and score each query variant.
- **Evidence** The title-only full-note run scored 9.6/75 with 53.3% recall@50. Diagnosis text and recent clinician turns raised the score to 16.7/75 and recall@50 to 66.7%, with complete coverage and valid codes. The arbitrary tail underperformed on transcripts. Review caught the first matcher treating a previous diagnosis as current. The revised matcher uses explicit heading boundaries and a regression test covers the case.
- **Revisit** Compare the same path against the enriched corpus, then use the per-note failures to guide dense retrieval and ranking.

## 2026-12-09 23:04 IST — Build an offline title-only Docker image

- **Commit reference** Same implementation commit, parent `8b0d651`.
- **Decision** Build the FTS snapshot and install its matching extension in the Linux build stage. Ship the app and those build artifacts together with the exact Compose entry point. Share the artifact directory and FTS loading between runtime and ingestion.
- **Options** Bundle an existing Windows artifact or build a portable, reproducible artifact inside the image from the supplied data.
- **Evidence** A no-cache Docker build from `d4fd0d3` built the Linux CPU image with the locked workspace, all 18,375 supplied categories and its FTS extension. The exact Compose command produced 63 valid predictions offline with no API keys, matched the local dev score, and passed three synthetic checks. The local enriched artifact remained locked by VS Code.
- **Revisit** Verify redistribution terms for enriched WHO data before changing the clean-clone build inputs.

## 2026-12-09 23:18 IST — Expose candidate ranks for lexical error analysis

- **Commit reference** `cd9be16` is the parent of the commit carrying this evaluation increment.
- **Decision** Extend the existing evaluation script with optional per-note JSONL, top-1 and top-3 metrics, style counts and retrieval-versus-ranking stages. Keep clinical text out of the report.
- **Options** Manually inspect predictions only, or export the already computed top-50 ranking alongside aggregate metrics.
- **Evidence** All 60 title-only report rows matched the unchanged official scorer. There were 16 top-three hits, 24 gold ranks between 4 and 50, and 20 gold codes outside the top 50. The Docker smoke run again produced 60 valid predictions with score 16.7/75. The enriched comparison remained blocked by the VS Code database handle at the time of this entry.
- **Revisit** Compare the same candidate records across the two existing snapshots when that connection is released.

## 2026-12-09 23:24 IST — Freeze deterministic lexical comparison results

- **Commit reference** Same evaluation increment, parent `cd9be16`.
- **Decision** Use one DuckDB thread for lexical inference and evaluate both existing snapshots without rebuilding them. Continue packaging the reproducible title-only build in Docker.
- **Options** Retain parallel sums, round BM25 scores before sorting, or use serial aggregation to preserve stable order.
- **Evidence** Eight threads caused `dev-060` to alternate between tied candidates across runs. One thread reproduced all 60 candidate lists and scorer predictions for each snapshot. Title-only scored 16.7/75 and enriched scored 35.0/75. Enriched recall@10/20/50 was 71.7%/80.0%/86.7%, with complete valid predictions. The comparison became possible after disconnecting the active DBCode connection in VS Code. Enrichment improved 21 top-three misses and regressed three hits.
- **Revisit** Use the 18 remaining enriched ranking misses and eight retrieval misses to guide the next milestone. Recheck deterministic ordering if retrieval parallelism changes.

## 2026-12-09 23:37 IST — Run revision-pinned E5 through native OpenVINO

- **Commit reference** `2c964f8` is the parent of the implementation increment carrying this entry.
- **Decision** Use the official multilingual E5 Small OpenVINO files at revision `614241f622f53c4eeff9890bdc4f31cfecc418b3`. Verify file SHA-256 values, tokenize locally, apply query/passage prefixes, masked mean pooling and L2 normalization. Store 384-dimensional vectors and a corpus/model manifest in DuckDB.
- **Options** Export through PyTorch/Optimum or load the already published OpenVINO model with the native tokenizer.
- **Evidence** CPU inference produced unit-length 384-dimensional vectors and a 0.9003 cosine for the synthetic pair Cholera/Cólera. The 18,375 title vectors were generated in batches. Resume reused those saved vectors after correcting a DuckDB 2.0 lambda syntax failure in validation.
- **Revisit** The optional NPU probe rejected FP32 precision. Keep CPU as the supported path until a separate precision-compatible NPU experiment is justified.

## 2026-12-09 23:37 IST — Compare equal-weight lexical and semantic ranks

- **Commit reference** Same increment, parent `2c964f8`.
- **Decision** Use exact DuckDB cosine and RRF with equal weights, k=60 and 50 candidates from each retriever. Reuse clinical query preparation and retain explicit retrieval mode switches and lexical fallback.
- **Options** Semantic-only retrieval, direct score mixing, or reciprocal rank fusion over the two ordered code lists.
- **Evidence** Initial title-only scores were 16.7/75 lexical, 15.4 semantic and 20.0 hybrid. Hybrid recall@50 reached 75.0%. Enriched embeddings and the Docker model build were still in progress when this decision was recorded.
- **Revisit** Select deployment defaults after the enriched comparison, including recovered lexical misses and regressed correct predictions.

## 2026-12-09 23:48 IST — Retain lexical default after the enriched hybrid comparison

- **Commit reference** `38dc9cd` is the parent of the evaluation commit carrying this entry.
- **Decision** Retain lexical as the default and expose semantic/hybrid as explicit modes. Keep semantic-only execution free of BM25 work unless fallback is necessary.
- **Options** Switch the default globally to hybrid, choose a corpus-dependent default, or preserve explicit mode selection after evaluating both corpora.
- **Evidence** Scores on the enriched corpus were 35.0/75 lexical, 17.9 semantic and 34.6 hybrid. Semantic recovered three of the eight lexical top-50 misses, and fusion kept those three but lost four other top-50 hits. Fusion added five top-three hits and lost six. Title-only hybrid scored 20.0/75. A clean no-cache Docker build at `38dc9cd` packaged model files and vectors, ran offline and reproduced the title scores. The final working-tree Docker build passed all three modes offline with complete coverage and reproduced semantic 15.4/75 and hybrid 20.0/75.
- **Revisit** Address specificity and ranking with the recorded candidate lists before changing fusion weights or adding another model.

## 2026-12-10 00:25 IST - Preserve lexical candidates before clinical ranking

- **Commit reference** Parent `131de18`, implementation commit carrying this entry.
- **Decision** Keep typed retrieval evidence, separate retrieval/fusion/orchestration, and offer a union of the first 50 lexical and first 20 semantic candidates. Retain weighted RRF and use title 1:1 / enriched 3:1 as automatic local fallback.
- **Options** Equal-weight RRF alone, two lexical-dominant weights (2:1 and 3:1), or lexical-preserving union before clinical selection.
- **Evidence** All 360 historical candidate lists matched exactly after refactoring. Across all 60 dev notes, enriched scores were 35.0 lexical, 34.6 RRF 1:1, 38.3 RRF 2:1 and 38.7 RRF 3:1. Union pool recall reached 91.7% while preserving every lexical top-50 hit. Title 1:1 remained the strongest tested local title score at 20.0. The 38-test suite passed.
- **Revisit** This is a small exploratory dev comparison. Revisit the chosen weights on independently labeled data, without expanding tuning on the same 60 notes.

## 2026-12-10 00:25 IST - Bound one clinical ranking request per note

- **Commit reference** Same implementation commit, parent `131de18`.
- **Decision** Use direct OpenAI/Anthropic SDKs at fixed allowed endpoints, candidate-restricted structured outputs and one $0.90 run ledger. Reserve UTF-8 byte upper bounds plus framing and capped output before requests. Keep unknown-usage reservations, zero retries and local fallback. Preserve up to three supported codes without automatically filling a valid short clinical answer.
- **Options** LLM-first coding, framework/tool loops, or a single clinical request grounded in a preserved candidate pool.
- **Evidence** Official docs list GPT-6 Luna and Claude Haiku 5.5 as active at $0.10/$0.50 per million input/output tokens for these short prompts. Account access is not verified without grading-provider keys. The user's Groq credential authenticated and GPT-OSS 120B answered one synthetic structured request correctly, using 576 input and 61 output tokens. Existing vehicle-project settings and client usage informed the explicit Groq development option. The Groq card lists $0.33/$0.71; its account limit is 8,000 tokens/minute, so a 12-note balanced comparison is paced. All 120 existing dev contexts fit the input cap after removing repeated JSON field names; this is a mocked transport-size check, not an accuracy evaluation.
- **Revisit** Complete hosted comparisons and verify actual OpenAI/Anthropic account access and proxy execution before submission. Docker image testing is deferred by explicit user instruction.

## 2026-12-10 00:40 IST - Rotate validated Groq development credentials

- **Commit reference** Parent `63256e3`, rotation commit carrying this entry.
- **Decision** Follow the user's explicit request to rotate working Groq keys between development requests. Keep one shared request/cost ledger and account-aware pacing. Do not add per-note retries or a provider/model route framework.
- **Options** One verified credential, per-request round-robin through verified keys, or a full fallback route pool.
- **Evidence** Ten of eleven supplied credentials authenticated and listed GPT-OSS 120B; one returned HTTP 401 and was excluded. Only validated credentials are saved in ignored `.env`. The rotation regression checks wraparound, four single requests and one accumulated budget. All 42 tests passed.
- **Revisit** Verify current key validity before later development runs. Rotation does not establish a larger account-level allowance. Grading auto-selection still permits only OpenAI/Anthropic.

## 2026-12-10 00:46 IST - Keep hosted development evidence separate from submission claims

- **Commit reference** Parent `1198482`, evaluation commit carrying this entry.
- **Decision** Retain one clinical prompt and the lexical-preserving union. Use equal-weight fusion hints for the clinical pool and separately selected artifact-specific RRF weights for fallback. Report full local scores, paired 12-note Groq scores and six-case synthetic results separately.
- **Options** Treat enriched/Groq scores as submission evidence, expand repeated dev tuning, or publish bounded measurements with explicit artifact/provider/sample limits.
- **Evidence** Paired Groq scores were 31.2/75 title-only and 52.1/75 enriched, with all 24 requests validated and no fallbacks. Estimated 300-note Groq costs were $0.347/$0.517, without cache discounts; actual allowed-provider usage is unknown. Both independent six-case runs reached 5/6 top-1. The final enriched run successfully rotated six distinct validated credentials. Parent specificity and missing cough candidates remained observed failures. All 42 tests passed; actual offline CLI and SDK proxy-failure runs retained full coverage and local scores. The original scorer remains unchanged with its pre-existing lint/format issues.
- **Revisit** Verify actual allowed-model access and the grading proxy, then perform the deferred clean-clone Docker image test before submission. Evaluate broader independent cases before making a hidden-score estimate.

## 2026-12-10 01:05 IST — Reuse retrieved rankings for hosted and local prediction

- **Commit reference** Containing commit, parent `1c92110`.
- **Decision** Group retrieval code into search and fusion modules. Reuse one lexical/semantic search result to construct both clinical candidate union and weighted local fallback. Preserve existing import and CLI contracts, stored artifacts and ranking weights.
- **Options** Keep the existing repeated retrieval, or derive both rankings from the same candidate lists.
- **Evidence** Source inspection found two calls to `retrieve_candidates` for each active automatic hosted prediction. The regression test now checks one retrieval per prediction and the same weighted fallback. Runtime verification is pending on the user's machine; no new score or latency is claimed.
- **Revisit** Compare all 60 predictions and candidate lists with the previous baselines; inspect actual latency and fallback results.

## 2026-12-10 01:07 IST — Separate clinical context from provider execution

- **Commit reference** Containing commit, parent `f48b7bd`.
- **Decision** Keep the one-call ranker and existing prompt serialization, and place metadata and context preparation in their own module. Retain authorized Groq round-robin key selection, shared budget, pacing and grading-provider restrictions. Handle development client initialization failures in the same way as grading-provider initialization failures.
- **Options** Rewrite the client or preserve the tested transport and extract context preparation only.
- **Evidence** Source review showed provider connection, metadata lookup, compaction, validation and API accounting in one file; the development initialization path also lacked the recoverable transport-error boundary. Existing tests are retained and a regression case covers invalid development transport. Execution is pending locally.
- **Revisit** Verify model calls, exact prompt payloads, budget accounting, wraparound and official scorer results before changing clinical prompt contents.

## 2026-12-10 01:09 IST — Prepare portable source snapshot for Docker

- **Commit reference** Containing commit, parent `ad4f349`.
- **Decision** Export only original WHO JSON-LD and fetch timestamps to a compressed archive with release and supplied-taxonomy fingerprint; rebuild search indexes and embeddings in Docker. Keep credentials and local databases out of Git. Attribute WHO and preserve source identifiers.
- **Options** Ship the local DuckDB file, fetch WHO during the grading build, or package a portable source archive.
- **Evidence** WHO terms sections 1.2–1.3 permit incorporation subject to source attribution, preservation of identifiers and no unauthorized adaptation. The existing cached hierarchy has complete coverage according to earlier recorded checks. A round-trip and atomic-rejection test is added; archive export, size, clean-clone build and score still need local verification.
- **Revisit** Inspect the actual archive and applicable terms before distributing it. If the bundle is too large or compliance is uncertain, keep the title-only build.

## 2026-12-10 01:10 IST — Keep evaluation entry points small and source identifiers intact

- **Commit reference** Containing commit, parent `1521ca6`.
- **Decision** Keep the script as argument parsing and official label normalization; place evaluation and summary logic in the package. Preserve report metrics, prediction files, pacing and key rotation. Retain full source URI and title for candidates and relatives in hosted context; allow a minimal context when optional metadata exceeds the bound.
- **Options** Continue expanding the script, or separate evaluation from its CLI. Strip source identifiers for token economy, or preserve identifiers and omit optional detail first.
- **Evidence** Source inspection found a large evaluation entry point and stripped hierarchy URIs in the ranker context. The WHO terms require source code, title and URI in storage/transmission when incorporating the classification. Existing metrics and cost limits remain; a summary regression and candidate URI assertion are added. Full evaluation and token-budget effects are pending.
- **Revisit** Run the 60-note local and hosted evaluations and compare actual output coverage, ranking, costs and context-limit counts.
