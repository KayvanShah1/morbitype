"""Read-only lexical retrieval over a built DuckDB FTS snapshot."""

import re
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from math import isfinite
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


@dataclass(frozen=True)
class Candidate:
    code: str
    lexical_rank: int | None = None
    lexical_score: float | None = None
    semantic_rank: int | None = None
    semantic_score: float | None = None
    fusion_score: float | None = None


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
        from morbitype.embeddings import validate_embeddings
        from morbitype.encoder import E5Encoder

        validate_embeddings(connection)
        return E5Encoder(directory)
    except (ImportError, OSError, ValueError, RuntimeError, duckdb.Error) as error:
        get_logger(__name__).warning("Semantic retrieval unavailable", extra={"reason": type(error).__name__})
        return None


def merge_candidates(lexical: list[Candidate], semantic: list[Candidate]) -> dict[str, Candidate]:
    merged = {candidate.code: candidate for candidate in lexical}
    for candidate in semantic:
        previous = merged.get(candidate.code, candidate)
        merged[candidate.code] = replace(
            previous, semantic_rank=candidate.semantic_rank, semantic_score=candidate.semantic_score
        )
    return merged


def fuse_candidates(
    lexical: list[Candidate],
    semantic: list[Candidate],
    limit: int,
    *,
    lexical_weight: float = 1.0,
    semantic_weight: float = 1.0,
) -> list[Candidate]:
    if not all(isfinite(weight) and weight >= 0 for weight in (lexical_weight, semantic_weight)) or not (
        lexical_weight + semantic_weight
    ):
        raise ValueError("Fusion weights must be finite, nonnegative and not both zero")
    candidates = []
    for candidate in merge_candidates(lexical, semantic).values():
        score = (lexical_weight / (60 + candidate.lexical_rank) if candidate.lexical_rank else 0) + (
            semantic_weight / (60 + candidate.semantic_rank) if candidate.semantic_rank else 0
        )
        candidates.append(replace(candidate, fusion_score=score))
    return sorted(candidates, key=lambda candidate: (-candidate.fusion_score, candidate.code))[:limit]


def union_candidates(
    lexical: list[Candidate], semantic: list[Candidate], *, lexical_weight=1.0, semantic_weight=1.0
) -> list[Candidate]:
    """Preserve all 50 lexical candidates, then supplement with the first 20 semantic hits."""
    pool = merge_candidates(lexical[:50], semantic[:20])
    scored = fuse_candidates(
        lexical[:50],
        semantic,
        len(lexical) + len(semantic),
        lexical_weight=lexical_weight,
        semantic_weight=semantic_weight,
    )
    details = {candidate.code: candidate for candidate in scored}
    return [details[code] for code in pool]


def fuse_rankings(lexical: list[str], semantic: list[str], limit: int) -> list[str]:
    """Compatibility wrapper for the original equal-weight code-list interface."""
    return [
        candidate.code
        for candidate in fuse_candidates(
            [Candidate(code, lexical_rank=rank) for rank, code in enumerate(dict.fromkeys(lexical), 1)],
            [Candidate(code, semantic_rank=rank) for rank, code in enumerate(dict.fromkeys(semantic), 1)],
            limit,
        )
    ]


def lexical_search(connection, queries: list[str], limit: int) -> list[Candidate]:
    for query in queries:
        rows = connection.execute(_SQL.bm25, [query, limit]).fetchall()
        if rows:
            return [
                Candidate(code, lexical_rank=rank, lexical_score=score) for rank, (code, score) in enumerate(rows, 1)
            ]
    return []


def semantic_search(connection, query: str, limit: int, encoder) -> list[Candidate]:
    if encoder is None or encoder.failed or not query:
        return []
    try:
        vector = encoder.encode([query])[0].tolist()
        rows = connection.execute(_DENSE_SQL.semantic, [vector, limit]).fetchall()
        return [Candidate(code, semantic_rank=rank, semantic_score=score) for rank, (code, score) in enumerate(rows, 1)]
    except (OSError, ValueError, RuntimeError, duckdb.Error) as error:
        encoder.failed = True
        get_logger(__name__).warning("Semantic inference failed, using lexical", extra={"reason": type(error).__name__})
        return []


def retrieve_candidates(
    connection: duckdb.DuckDBPyConnection,
    text: str,
    limit: int = 50,
    *,
    mode: str = "lexical",
    encoder=None,
    lexical_weight: float = 1.0,
    semantic_weight: float = 1.0,
) -> list[Candidate]:
    if mode not in {"lexical", "semantic", "hybrid", "union"} or limit < 1:
        raise ValueError("Invalid retrieval mode or candidate limit")
    queries = prepare_queries(text)
    candidate_limit = max(50, limit) if mode in {"hybrid", "union"} else limit
    semantic = (
        semantic_search(connection, queries[0] if queries else "", candidate_limit, encoder)
        if mode != "lexical"
        else []
    )
    if mode == "semantic" and semantic:
        return semantic
    lexical = lexical_search(connection, queries, candidate_limit)
    if mode == "union" and (lexical or semantic):
        return union_candidates(lexical, semantic, lexical_weight=lexical_weight, semantic_weight=semantic_weight)
    if mode == "hybrid" and semantic:
        return fuse_candidates(lexical, semantic, limit, lexical_weight=lexical_weight, semantic_weight=semantic_weight)
    if lexical:
        return lexical[:limit]
    return [Candidate(connection.execute(_SQL.fallback).fetchone()[0])]


def search_codes(connection, text: str, limit: int, **kwargs) -> list[str]:
    return [candidate.code for candidate in retrieve_candidates(connection, text, limit, **kwargs)][:limit]
