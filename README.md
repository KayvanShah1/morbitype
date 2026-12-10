# Morbitype

Experimental ICD-11 clinical coding project. Previous implementations and measurements remain in [archive/v1](https://github.com/KayvanShah1/morbitype/tree/archive/v1) and [archive/v2](https://github.com/KayvanShah1/morbitype/tree/archive/v2).

## Setup

Python 3.14, uv and the original uv_build backend.

```sh
uv sync
uv run pytest
```

Copy `.env.example` to `.env` only when configuring external services. Generated data goes under `data/raw/`, `data/processed/`, `data/embeddings/` and `artifacts/`; file logging is opt-in. Set `PROJECT_ROOT` to override the default workspace. Model libraries must be configured to use the project-local model directory when introduced.

## Development

Start with [the original assignment archive](docs/package/SugenEngTest.tgz), [the brief](docs/BRIEF.md), the supplied datasets, [the official scorer](scripts/score.py), and the [experiment notebook](notebooks/01_encoder_experiments.ipynb). The scaffold implements typed settings and logging only; enrichment, embeddings, retrieval, ranking and inference are not implemented yet. Add dependencies only when needed. No Docker runtime or accuracy claims for this iteration yet.

## Package layout

- `morbitype.dataset`: offline ingestion, catalogue preparation, batch embedding generation.
- `morbitype.models`: shared local encoder for offline and inference use.
- `morbitype.api`: WHO and LLM provider clients, including future key rotation.
- `morbitype.retrieval`, `ranking`, `pipeline`: inference stages.
- `morbitype.settings` and `utils`: shared configuration and logging.

Thin scripts will invoke the dataset modules once implemented. This is one Python distribution, not a multi-package workspace.
