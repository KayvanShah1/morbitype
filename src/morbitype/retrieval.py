"""Read-only lexical retrieval over a built DuckDB FTS snapshot."""

import re
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import duckdb

from morbitype.knowledge import load_fts, validate_manifest
from morbitype.sql_templates import load_queries

_SQL = load_queries("morbitype", "retrieval.sql.jinja")
_DIAGNOSIS = re.compile(
    r"(?:^|[.!?;|])[ \t]*(?:imp(?:ression)?|dx|diagnosis|assessment)[ \t]*:[ \t]*",
    re.IGNORECASE | re.MULTILINE,
)
_PLAN = re.compile(r"\b(?:plan|rx|mx|management|treatment)\s*:", re.IGNORECASE)
_CLINICIAN = re.compile(r"^[ \t]*(?:doctor|clinician|provider)[ \t]*:[ \t]*([^\r\n]+)", re.IGNORECASE | re.MULTILINE)


@contextmanager
def open_index(database: Path) -> Iterator[duckdb.DuckDBPyConnection]:
    if not database.is_file():
        raise ValueError(f"Knowledge base missing at {database}. Build it with data-integration init and index.")
    with duckdb.connect(
        str(database),
        read_only=True,
        # A single thread keeps BM25 floating-point sums stable for tied candidates.
        config={"autoinstall_known_extensions": False, "autoload_known_extensions": False, "threads": 1},
    ) as connection:
        validate_manifest(connection)
        snapshot = connection.execute(_SQL.snapshot).fetchone()
        if snapshot is None:
            raise ValueError("FTS snapshot is missing. Run data-integration index.")
        categories, enriched, documents, valid_codes = connection.execute(_SQL.corpus_size).fetchone()
        if not categories or documents != categories or valid_codes != categories or snapshot[0] != enriched:
            raise ValueError("FTS snapshot is stale or incomplete. Run data-integration index.")
        load_fts(connection)
        connection.execute(_SQL.disable_external_access)
        connection.execute(_SQL.bm25, ["diagnosis", 1]).fetchall()
        yield connection


def search_codes(connection: duckdb.DuckDBPyConnection, text: str, limit: int) -> list[str]:
    """Return unique allowed codes ranked by BM25, with a deterministic empty-result fallback."""
    text = text.encode("utf-8", errors="replace").decode("utf-8")
    headings = list(_DIAGNOSIS.finditer(text))
    if headings:
        diagnosis = text[headings[-1].end() :].lstrip().partition("\n")[0]
        focused = _PLAN.split(diagnosis, maxsplit=1)[0]
    else:
        focused = " ".join(_CLINICIAN.findall(text)[-2:])
    for query in dict.fromkeys((focused.strip(), text.strip())):
        if query:
            rows = connection.execute(_SQL.bm25, [query, limit]).fetchall()
            if rows:
                return [code for (code,) in rows]
    return [connection.execute(_SQL.fallback).fetchone()[0]]
