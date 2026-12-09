FROM ghcr.io/astral-sh/uv:0.13.12 AS uv
FROM python:3.14-slim AS build

COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy

COPY pyproject.toml uv.lock README.md ./
COPY src ./src
COPY data_integration ./data_integration
RUN uv sync --locked --all-packages --no-dev --no-editable

COPY data/ ./data/
RUN .venv/bin/data-integration init \
    && if [ -f data/who-mms-2026-01.jsonl.gz ]; then \
        .venv/bin/data-integration import data/who-mms-2026-01.jsonl.gz; \
    fi \
    && .venv/bin/data-integration index --install-fts
RUN .venv/bin/python -m morbitype.embeddings --download --db /app/artifacts/icd11.duckdb

FROM python:3.14-slim
WORKDIR /app
COPY --from=build /app/.venv /app/.venv
COPY --from=build /app/artifacts/icd11.duckdb /app/artifacts/icd11.duckdb
COPY --from=build /app/artifacts/models /app/artifacts/models
COPY --from=build /app/data/WHO-NOTICE.md /app/WHO-NOTICE.md
COPY --from=build /root/.duckdb /root/.duckdb
ENTRYPOINT ["/app/.venv/bin/morbitype"]
