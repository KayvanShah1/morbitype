# Morbitype

Morbitype proposes up to three ICD-11 MMS 2026-01 codes per outpatient note and writes JSONL incrementally.

```sh
docker compose run coder /in/notes.jsonl /out/predictions.jsonl
```

The image builds DuckDB FTS/vectors and packages E5 Small for offline CPU inference. An optional cached WHO archive can enrich the build; otherwise it uses the supplied titles. With `OPENAI_API_KEY` or `ANTHROPIC_API_KEY`, the exact command uses a single structured clinical ranking request per note through `HTTPS_PROXY`. Missing keys, provider failures and budget limits retain local predictions. Use `--ranker off` for explicit offline execution. Docker image testing of the current milestone is deferred at the user's request.

```sh
uv sync --locked --all-packages
uv run --locked morbitype --db artifacts/title-only.duckdb --ranker off in/notes.jsonl out/predictions.jsonl
```

The strongest verified local title-only configuration scored **20.0/75** on all 60 dev notes. The original lexical baseline remains available through `--mode lexical --ranker off` at **16.7/75**. Local enriched RRF at 3:1 scored **38.7/75**. The historical clean-clone image is title-only; enriched archive packaging is available but has not yet been run. These are development measurements, not a measured hidden score.

Groq GPT-OSS is development-only and requires an explicit evaluation option. On the paired 12-note sample it scored 31.2/75 title-only and 52.1/75 enriched, with zero fallbacks. These are separate from the full 60-note local scores. [Clinical ranking, costs and evaluation](docs/discussions/clinical-ranking.md) records hosted results separately from the submission artifact. Six independently reviewed synthetic cases cover specificity, negation, Spanish, uncertainty and unrelated history; they provide narrow smoke coverage.

The additional metadata comes from versioned WHO MMS API responses ([attribution and terms](data/WHO-NOTICE.md)). Model files are revision-pinned multilingual E5 Small under its MIT license. Independent review caught an AI-generated fallback path dropping the configured semantic weight; the fix and regression test preserve the selected local ordering on API errors.

[Setup and ingestion](data_integration/README.md) | [Architecture](docs/discussions/architecture.md) | [Decision log](docs/DECISIONS.md)
