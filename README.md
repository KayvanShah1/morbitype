# Morbitype

Morbitype is a clinical coding project for ICD-11 MMS 2026-01. The data integration package builds the local DuckDB knowledge base from the supplied taxonomy and optionally enriches it with the WHO API.

```sh
uv sync --locked --all-packages
uv run --locked data-integration init
uv run --locked data-integration status
```

The title-only build works without WHO credentials. See the [data integration guide](data_integration/README.md) for sample enrichment, resuming a full download, and building the FTS index. The [architecture](docs/discussions/architecture.md) records verified coverage and the [decision log](docs/DECISIONS.md) records implementation choices.
