# Decision log

## 2026-12-10 — Iteration 3 scaffold

Previous versions are preserved in archive/v1 and archive/v2. Restore only configuration, logging and operation timing; keep model and retrieval implementations deferred until notebook experiments justify them. Default file logging off and settings lazy to minimize machine-specific side effects. Python 3.12 is the initial development target for compatibility with ML packages. Revisit after selecting an encoder. No accuracy or runtime measurements for the new implementation yet.
