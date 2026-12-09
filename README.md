# Morbitype

Morbitype proposes up to three ICD-11 MMS 2026-01 codes per outpatient note. The offline baseline queries DuckDB FTS and writes predictions incrementally.

Place the input JSONL at `in/notes.jsonl`, then run:

```sh
docker compose run coder /in/notes.jsonl /out/predictions.jsonl
```

The image builds its title-only index from the supplied MMS taxonomy and uses the bundled FTS extension offline. For a local run:

```sh
uv sync --locked --all-packages
uv run --locked data-integration --db artifacts/title-only.duckdb init
uv run --locked data-integration --db artifacts/title-only.duckdb index --install-fts
uv run --locked morbitype --db artifacts/title-only.duckdb in/notes.jsonl out/predictions.jsonl
```

The title-only dev baseline scored **16.7/75** with 20.0% top-1, 26.7% top-3, and all 60 notes covered. Candidate recall at 10, 20, and 50 was 48.3%, 58.3%, and 66.7%. The clean-clone Docker run also passed three synthetic checks for assessment priority, transcript handling, and empty-input fallback. [Evaluation commands and results](docs/discussions/plan.md#lexical-baseline-results)

Using the existing WHO-enriched snapshot raised the dev score to **35.0/75**, with 41.7% top-1, 56.7% top-3, and 86.7% recall@50. This snapshot remains local. Docker uses the reproducible title-only build.

The optional WHO-enriched snapshot can be built separately. [Data integration guide](data_integration/README.md) · [Architecture](docs/discussions/architecture.md) · [Decision log](docs/DECISIONS.md)
