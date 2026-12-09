"""Candidate records and deterministic rank fusion."""

from dataclasses import dataclass, replace
from math import isfinite


@dataclass(frozen=True)
class Candidate:
    code: str
    lexical_rank: int | None = None
    lexical_score: float | None = None
    semantic_rank: int | None = None
    semantic_score: float | None = None
    fusion_score: float | None = None


def merge_candidates(lexical: list[Candidate], semantic: list[Candidate]) -> dict[str, Candidate]:
    merged = {candidate.code: candidate for candidate in lexical}
    for candidate in semantic:
        previous = merged.get(candidate.code, candidate)
        merged[candidate.code] = replace(
            previous, semantic_rank=candidate.semantic_rank, semantic_score=candidate.semantic_score
        )
    return merged


def score_candidates(
    lexical: list[Candidate],
    semantic: list[Candidate],
    lexical_weight: float,
    semantic_weight: float,
) -> dict[str, Candidate]:
    if not all(isfinite(weight) and weight >= 0 for weight in (lexical_weight, semantic_weight)) or not (
        lexical_weight + semantic_weight
    ):
        raise ValueError("Fusion weights must be finite, nonnegative and not both zero")
    scored = {}
    for code, candidate in merge_candidates(lexical, semantic).items():
        score = (lexical_weight / (60 + candidate.lexical_rank) if candidate.lexical_rank else 0) + (
            semantic_weight / (60 + candidate.semantic_rank) if candidate.semantic_rank else 0
        )
        scored[code] = replace(candidate, fusion_score=score)
    return scored


def fuse_candidates(
    lexical: list[Candidate],
    semantic: list[Candidate],
    limit: int,
    *,
    lexical_weight: float = 1.0,
    semantic_weight: float = 1.0,
) -> list[Candidate]:
    scored = score_candidates(lexical, semantic, lexical_weight, semantic_weight)
    return sorted(scored.values(), key=lambda candidate: (-candidate.fusion_score, candidate.code))[:limit]


def union_candidates(
    lexical: list[Candidate], semantic: list[Candidate], *, lexical_weight=1.0, semantic_weight=1.0
) -> list[Candidate]:
    """Keep lexical top 50 and append semantic top 20; retain both ranks."""
    lexical = lexical[:50]
    pool = merge_candidates(lexical, semantic[:20])
    scored = score_candidates(lexical, semantic, lexical_weight, semantic_weight)
    return [scored[code] for code in pool]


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
