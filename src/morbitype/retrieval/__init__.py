"""Retrieve candidates once and choose an ordering for prediction."""

from morbitype.retrieval.fusion import Candidate, fuse_candidates, fuse_rankings, union_candidates
from morbitype.retrieval.search import fallback_candidate, lexical_search, load_encoder, open_index, prepare_queries
from morbitype.retrieval.search import semantic_search

__all__ = [
    "Candidate",
    "fuse_candidates",
    "fuse_rankings",
    "load_encoder",
    "open_index",
    "prepare_queries",
    "retrieve_candidates",
    "retrieve_rankings",
    "search_codes",
    "select_candidates",
    "union_candidates",
]


def retrieve_rankings(connection, text, limit=50, *, mode="lexical", encoder=None):
    """Return the two ranked lists; skip search paths the mode does not need."""
    if mode not in {"lexical", "semantic", "hybrid", "union"} or limit < 1:
        raise ValueError("Invalid retrieval mode or candidate limit")
    queries = prepare_queries(text)
    size = max(50, limit) if mode in {"hybrid", "union"} else limit
    semantic = semantic_search(connection, queries[0] if queries else "", size, encoder) if mode != "lexical" else []
    lexical = [] if mode == "semantic" and semantic else lexical_search(connection, queries, size)
    return lexical, semantic


def select_candidates(
    connection, lexical, semantic, limit=50, *, mode="lexical", lexical_weight=1.0, semantic_weight=1.0
):
    if mode == "semantic" and semantic:
        return semantic[:limit]
    if mode == "union" and (lexical or semantic):
        return union_candidates(lexical, semantic, lexical_weight=lexical_weight, semantic_weight=semantic_weight)
    if mode == "hybrid" and semantic:
        return fuse_candidates(
            lexical, semantic, limit, lexical_weight=lexical_weight, semantic_weight=semantic_weight
        )
    return lexical[:limit] or [fallback_candidate(connection)]


def retrieve_candidates(
    connection, text, limit=50, *, mode="lexical", encoder=None, lexical_weight=1.0, semantic_weight=1.0
):
    lexical, semantic = retrieve_rankings(connection, text, limit, mode=mode, encoder=encoder)
    return select_candidates(
        connection, lexical, semantic, limit, mode=mode, lexical_weight=lexical_weight, semantic_weight=semantic_weight
    )


def search_codes(connection, text: str, limit: int, **kwargs) -> list[str]:
    return [candidate.code for candidate in retrieve_candidates(connection, text, limit, **kwargs)][:limit]
