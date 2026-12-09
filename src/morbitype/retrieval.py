"""Read-only lexical retrieval over a built DuckDB FTS snapshot."""

import re
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import duckdb

from morbitype.knowledge import load_fts, validate_manifest
from morbitype.sql_templates import load_queries
from morbitype.utils.logger import get_logger

_SQL = load_queries("morbitype", "retrieval.sql.jinja")
_DENSE_SQL = load_queries("morbitype", "embeddings.sql.jinja")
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


def prepare_queries(text: str) -> list[str]:
    """Keep the existing diagnosis focus and full-note fallback for both retrievers."""
    text = text.encode("utf-8", errors="replace").decode("utf-8")
    headings = list(_DIAGNOSIS.finditer(text))
    if headings:
        diagnosis = text[headings[-1].end() :].lstrip().partition("\n")[0]
        focused = _PLAN.split(diagnosis, maxsplit=1)[0]
    else:
        focused = " ".join(_CLINICIAN.findall(text)[-2:])
    return list(dict.fromkeys(query for query in (focused.strip(), text.strip()) if query))


def load_encoder(connection: duckdb.DuckDBPyConnection, directory: Path):
    """Try local dense artifacts once, retaining lexical availability on failure."""
    try:
        from morbitype.embeddings import E5Encoder, validate_embeddings

        validate_embeddings(connection)
        return E5Encoder(directory)
    except (ImportError, OSError, ValueError, RuntimeError, duckdb.Error) as error:
        get_logger(__name__).warning("Semantic retrieval unavailable", extra={"reason": type(error).__name__})
        return None


def fuse_rankings(lexical: list[str], semantic: list[str], limit: int) -> list[str]:
    scores = {}
    for ranking in (lexical, semantic):
        for rank, code in enumerate(dict.fromkeys(ranking), 1):
            scores[code] = scores.get(code, 0.0) + 1.0 / (60 + rank)
    return sorted(scores, key=lambda code: (-scores[code], code))[:limit]


def search_codes(
    connection: duckdb.DuckDBPyConnection, text: str, limit: int, *, mode: str = "lexical", encoder=None
) -> list[str]:
    """Return valid codes using lexical, semantic or equal-weight reciprocal rank fusion."""
    if mode not in {"lexical", "semantic", "hybrid"} or limit < 1:
        raise ValueError("Invalid retrieval mode or candidate limit")
    queries = prepare_queries(text)
    lexical = []
    candidate_limit = max(50, limit) if mode == "hybrid" else limit
    for query in queries:
        if query:
            rows = connection.execute(_SQL.bm25, [query, candidate_limit]).fetchall()
            if rows:
                lexical = [code for (code,) in rows]
                break
    if mode != "lexical" and encoder is not None and not getattr(encoder, "failed", False) and queries:
        try:
            vector = encoder.encode([queries[0]])[0].tolist()
            semantic = [row[0] for row in connection.execute(_DENSE_SQL.semantic, [vector, candidate_limit]).fetchall()]
            if mode == "semantic":
                return semantic
            return fuse_rankings(lexical, semantic, limit)
        except (OSError, ValueError, RuntimeError, duckdb.Error) as error:
            encoder.failed = True
            get_logger(__name__).warning(
                "Semantic inference failed, using lexical", extra={"reason": type(error).__name__}
            )
    if lexical:
        return lexical[:limit]
    return [connection.execute(_SQL.fallback).fetchone()[0]]
