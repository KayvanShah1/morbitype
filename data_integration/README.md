# Build the ICD-11 knowledge base

Run these commands from the workspace root with Python 3.14 and uv.

```sh
uv sync --locked --all-packages
uv run --locked data-integration init
uv run --locked data-integration status
uv run --locked data-integration index --install-fts
```

`init` imports the supplied taxonomy into `artifacts/icd11.duckdb` and records its SHA-256. It works offline. `index --install-fts` downloads the official DuckDB 2.0.1 FTS extension for the current platform if needed. Subsequent `index` runs use that installed extension. Use the global `--db` option before the subcommand for a separate database, such as `data-integration --db artifacts/sample.duckdb init`.

The data integration settings create the artifact directory on startup. Set `ARTIFACTS_DIR` in the environment or root `.env` to change the default location. The `--db` option takes precedence for an individual command.

## Enrich with WHO

Set `WHO_ICD_API__CLIENT_ID` and `WHO_ICD_API__CLIENT_SECRET` through the environment or the ignored root `.env`. The client uses OAuth client credentials against WHO and requests English MMS release `2026-01`.

```sh
uv run --locked data-integration enrich --code 1A00 --code 1A03.Z --code CA40.0
uv run --locked data-integration enrich
uv run --locked data-integration index
uv run --locked data-integration status
```

The first command fetches the selected codes and their ancestors. Without `--code`, enrichment fills every supplied category and its ancestors, with four workers by default. Repeat the same command after an interruption or failed targets. The database reuses successful fetches, retains prior failures, and leaves missing categories searchable by their supplied titles. Run a single writer against each database.

Successful WHO responses are treated as a snapshot for the pinned release. If WHO corrects a previously cached response, build a fresh database with `--db` and validate its coverage before using it.

`status` reports coverage, field availability, unresolved parents, failure counts and FTS freshness as JSON. Earlier failures remain visible after recovery. Rebuild the FTS snapshot after adding category metadata. If you built the initial schema version, run `init` and then `index` to upgrade it offline and preserve cached WHO responses. A read-only consumer needs the same DuckDB release and a preinstalled platform-matched FTS extension.

The generated database includes original WHO JSON-LD responses, retrieval timestamps, normalized fields and source identifiers. It stays in the ignored `artifacts/` directory while distribution terms for the enriched snapshot are reviewed. ICD-11 content is from the World Health Organization under CC BY-ND 3.0 IGO. [WHO API documentation](https://icd.who.int/docs/icd-api/APIDoc-Version2/) · [WHO ICD-11 license](https://icd.who.int/docs/icd-api/license/)

## Offline enriched build

The cached full release can be exported without credentials or a new WHO download:

```sh
uv run --locked data-integration --db artifacts/icd11.duckdb export data/who-mms-2026-01.jsonl.gz
uv run --locked data-integration --db artifacts/restored.duckdb init
uv run --locked data-integration --db artifacts/restored.duckdb import data/who-mms-2026-01.jsonl.gz
uv run --locked data-integration --db artifacts/restored.duckdb index --install-fts
```

The archive contains the original JSON-LD objects and fetch timestamps, not credentials, local logs or DuckDB indexes. It must cover every supplied code and the rooted MMS hierarchy. Import checks the taxonomy fingerprint and is atomic; use a new database. The optional archive is included in the Docker build context when present, and the Dockerfile restores it before building FTS and embeddings. Without the archive, Docker still builds the title-only baseline.

See [WHO attribution and terms](../data/WHO-NOTICE.md). Verify the archive contents, license conditions, Git bundle size and actual restored score before committing the data or reporting an enriched submission score. This export/import path is awaiting local execution.
