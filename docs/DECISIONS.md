# Morbitype decisions

## 2026-12-10

### Archival and restart

- Preserved [v1](https://github.com/KayvanShah1/morbitype/tree/archive/v1) (original main, `1c92110`) and [v2](https://github.com/KayvanShah1/morbitype/tree/archive/v2) (finalization refactor, `ed6e2f6`) with their complete histories.
- Restarted main with a clean working tree in `55777ba`, retaining the original datasets, brief and official scorer. Restored the original assignment archive from v1.
- Retained configuration, logging and operation timing in `69ef6e5`; deferred the previous retrieval and model implementations.
- The archived enriched lexical score was 35.0/75, the best local hybrid score was 38.7/75, and candidate-union recall was 91.7% on 60 development notes. These are historical baselines, not results for the restart.

### Package structure and data lifecycle

- Organized the scaffold into `dataset/`, `models/` and `api/` in `12c1ac3`, with shared settings and utilities.
- Chose one Python distribution rather than independent workspace packages.
- Separate raw, prepared and embedded data; keep external clients in `api/` and reuse the local encoder for offline and inference workloads.
- Keep scripts thin. Implement each stage after the notebook experiment demonstrates a need.

```mermaid
flowchart LR
    A["WHO API"] --> B["Raw data"]
    B --> C["Prepared catalogue"]
    C --> D["Embeddings"]
    M["Shared encoder"] --> D
    M --> E["Query embedding"]
    E --> F["Retrieval and ranking"]
    D --> F
```

### Settings and logging

- Load settings lazily, use explicit project-local directories, and disable file logging by default.
- Use temporary paths in tests; avoid import-time filesystem writes.
- AppData access in the previous implementation has not been reproduced or diagnosed.

### Build and tooling

- Restored the original `uv_build` backend and Ruff configuration from v1.
- Reverted the initial Python 3.12 scaffold choice to the original Python 3.14 to align with Ruff's `py314` target.
- Retain only the current scaffold dependencies; do not restore the old workspace or unused ML dependencies.
- Resolve and generate a fresh lockfile for the new dependency set; do not copy the obsolete lockfile.

### Evaluation and thresholds

- Compare frozen encoders, data representations and clinical ranking against the official scorer.
- Treat candidate recall as a diagnostic metric and prioritize exact top-1 and top-3 accuracy.
- No similarity thresholds, ranking weights or encoder choices are finalized; determine these from measured experiments.
- The restart has no measured accuracy or runtime results yet. Revisit model compatibility and dependency choices when implementing the first encoder.

### Agent instructions and verification

- Restored durable engineering principles and verification-first guidance from both archival versions, adapted to the new subpackages and independent project scope.
- Keep one root-level `AGENTS.md` for Codex discovery. Introduce nested files only when directory-specific requirements arise.
- Separate targeted development checks from final milestone verification; record actual outcomes and blockers. Do not reinstate the archived retrieval strategy or obsolete submission requirements as mandatory implementation steps.

### Documentation simplification

- Condensed root AGENTS.md to non-overlapping engineering rules and one verification checklist; moved package descriptions to src/morbitype/README.md.
- Reframed the root README around clinical coding purpose, public market evidence, intended architecture and basic setup. Use status/stack badges only for verified project attributes; no performance or deployment claims for the scaffold.
- Preserve historical documentation and benchmark materials separately. No application or dependency changes.

### Settings parity with the original scaffold

- Restored project-relative model dumps, field documentation, grouped settings, and the executable settings/logging check from the first scaffold (`3138f40`).
- Added explicit idempotent workspace directory initialization, including raw data, processed data, embeddings and models. Keep construction and imports free of filesystem writes; the settings module entry point initializes directories deliberately.
- Exclude provider credentials from diagnostic logs. Keep lazy loading and opt-in file logging to avoid the earlier machine-specific side effects.
