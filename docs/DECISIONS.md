# Decision log

## 2026-12-10 — Iteration 3 scaffold

Previous versions are preserved in archive/v1 and archive/v2. Restore only configuration, logging and operation timing; keep model and retrieval implementations deferred until notebook experiments justify them. Default file logging off and settings lazy to minimize machine-specific side effects. Python 3.12 is the initial development target for compatibility with ML packages. Revisit after selecting an encoder. No accuracy or runtime measurements for the new implementation yet.

## 2026-12-10 — Organize subpackages

Separate offline data pipelines, local model encoding and external API clients into dataset, models and api subpackages of the same Python distribution. This follows the distinct execution lifecycles without introducing a workspace or duplicated configuration. Keep generated embeddings separate from prepared catalogue data. Modules remain placeholders pending experiments; no new runtime dependencies or accuracy claims.
