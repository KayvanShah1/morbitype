"""Prediction orchestration independent of command-line and JSONL handling."""

from dataclasses import dataclass
from math import isfinite
from time import perf_counter

from morbitype.ranking import ClinicalRanker, candidate_context
from morbitype.retrieval import Candidate, load_encoder, retrieve_rankings, select_candidates
from morbitype.settings import RankerSettings
from morbitype.sql_templates import load_queries

_SQL = load_queries("morbitype", "retrieval.sql.jinja")


@dataclass
class Prediction:
    codes: list[str]
    candidates: list[Candidate]
    ranking_status: str
    retrieval_ms: float
    ranking_ms: float


class Predictor:
    def __init__(
        self,
        connection,
        model_dir,
        config: RankerSettings,
        *,
        mode="auto",
        ranker="auto",
        lexical_weight=1.0,
        semantic_weight=1.0,
        development=None,
    ):
        self.connection = connection
        if not all(isfinite(w) and w >= 0 for w in (lexical_weight, semantic_weight)) or not (
            lexical_weight + semantic_weight
        ):
            raise ValueError("Fusion weights must be finite, nonnegative and not both zero")
        enriched = connection.execute(_SQL.snapshot).fetchone()[0]
        self.local_mode = "hybrid"
        self.local_lexical_weight = 3.0 if enriched else 1.0
        self.mode = mode
        self.lexical_weight = lexical_weight
        self.semantic_weight = semantic_weight
        self.ranker = ClinicalRanker(config, enabled=ranker != "off", development=development)
        needs_dense = mode in {"semantic", "hybrid", "union"} or (
            mode == "auto" and (self.local_mode != "lexical" or not self.ranker.disabled_reason)
        )
        self.encoder = load_encoder(connection, model_dir) if needs_dense else None

    def close(self):
        self.ranker.close()

    def predict(self, text: str) -> Prediction:
        text = text.encode("utf-8", errors="replace").decode("utf-8")
        started = perf_counter()
        mode = self.mode if self.mode != "auto" else ("union" if not self.ranker.disabled_reason else self.local_mode)
        lexical, semantic = retrieve_rankings(self.connection, text, 50, mode=mode, encoder=self.encoder)
        candidates = select_candidates(
            self.connection,
            lexical,
            semantic,
            50,
            mode=mode,
            lexical_weight=self.local_lexical_weight
            if self.mode == "auto" and mode == self.local_mode
            else self.lexical_weight,
            semantic_weight=self.semantic_weight,
        )
        fallback = candidates
        if self.mode == "auto" and mode != self.local_mode:
            fallback = select_candidates(
                self.connection,
                lexical,
                semantic,
                50,
                mode=self.local_mode,
                lexical_weight=self.local_lexical_weight,
                semantic_weight=self.semantic_weight,
            )
        retrieved = perf_counter()
        codes, status = None, self.ranker.disabled_reason or "local"
        if not self.ranker.disabled_reason and text.strip():
            context = candidate_context(self.connection, candidates)
            codes, status = self.ranker.rank(text, context)
        if codes is None:
            codes = [candidate.code for candidate in fallback[:3]]
        return Prediction(codes, candidates, status, (retrieved - started) * 1000, (perf_counter() - retrieved) * 1000)
