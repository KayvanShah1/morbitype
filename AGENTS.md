# Morbitype — engineering workflow

Read docs/BRIEF.md and scripts/score.py for the original coding objective. Preserve the supplied data and scorer. The project is now an independent experiment; do not assume the original submission deadline still applies.

- Start with the smallest measurable notebook experiment. Compare against the archived baselines. Add modules and dependencies when their use is demonstrated.
- Prefer plain functions, Parquet, direct SQL, and a single pretrained encoder at a time. Do not introduce a vector index, framework, or fine-tuning until justified by results.
- Separate ingestion, encoding, retrieval, and clinical ranking. Preserve multilingual and specificity-aware evaluation. Keep gold labels out of inference.
- Keep secrets, raw clinical text, downloaded artifacts and caches out of logs and Git. Configure model caches explicitly; tests use temporary directories and mocked external services. No import-time directory creation.
- Preserve provider key rotation when adding the optional LLM client; never commit credentials.
- Make small coherent commits. Record actual choices and evidence in docs/DECISIONS.md. Run relevant workflows, tests, lint, formatting and documentation checks at the end of each completed milestone. Report failures and checks not run.
- Keep external API clients in `morbitype.api`, offline dataset workflows in `morbitype.dataset`, and local encoders in `morbitype.models`. Reuse shared settings and utilities; scripts should be thin entry points.
- Preserve the original assignment archive under `docs/package/`, the uv_build backend, and the archived Ruff configuration. Keep Python and Ruff targets aligned.
