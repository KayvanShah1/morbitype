# Morbitype package

One Python distribution using a src layout. The current implementation contains shared configuration and logging; the data, model and inference modules are placeholders.

## Package layout

```text
morbitype/
├── api/
│   ├── who.py           WHO authentication and entity requests
│   └── llm.py           Optional model-provider clients and key rotation
├── dataset/
│   ├── ingestion.py     Resumable source data ingestion
│   ├── preparation.py   Catalogue normalization and representations
│   └── embeddings.py    Batch encoding and vector persistence
├── models/
│   └── encoder.py       Shared local tokenizer, encoder and pooling
├── utils/
│   ├── logger.py        Console and optional rotating-file logs
│   └── operation.py     Operation IDs and timing
├── settings.py           Typed environment and project paths
├── retrieval.py          Candidate retrieval
├── ranking.py            Clinical code ranking
└── pipeline.py           End-to-end orchestration
```

## Data lifecycle

Paths below are relative to the repository root.

| Location | Purpose |
| --- | --- |
| `data/raw/` | Cached source responses |
| `data/processed/` | Prepared catalogue and representations |
| `data/embeddings/` | Model-specific embeddings |
| `artifacts/` | Model cache and other generated artifacts |
| `logs/` | Optional file logs |

```mermaid
flowchart LR
    A["api/who.py"] --> B["dataset/ingestion.py"]
    B --> C["dataset/preparation.py"]
    C --> D["dataset/embeddings.py"]
    E["models/encoder.py"] --> D
    E --> F["retrieval.py"]
    D --> F
    F --> G["ranking.py"]
    H["api/llm.py"] -.-> G
```

External API transport stays in `api/`; the encoder is shared between batch preparation and inference. Scripts at the repository root will call these modules as thin entry points.

## Configuration and development

Use the root [environment template](../../.env.example). Settings load lazily through `get_settings()`; `PROJECT_ROOT` may override the default workspace. File logging is opt-in. Model caches must be configured explicitly when model dependencies are introduced.

Initialize workspace directories and inspect the loaded configuration and logging (provider credentials are excluded):

```bash
uv run python -m morbitype.settings
```

Settings construction does not create directories. Workflow entry points can call `get_settings().initialize_paths()` when needed.

Start with the [experiment notebook](../../notebooks/01_encoder_experiments.ipynb), inspect errors using the [official scorer](../../scripts/score.py), and promote only useful experiments to modules. Run the following from the repository root:

```bash
uv run pytest
uv run ruff check .
uv run ruff format --check .
```

Refer to [engineering instructions](../../AGENTS.md) and the [decision log](../../docs/DECISIONS.md) for implementation conventions and measured experiments. No inference CLI or model pipeline is runnable yet.
