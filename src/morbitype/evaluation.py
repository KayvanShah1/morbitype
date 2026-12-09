"""Evaluate the same predictor used by the CLI; gold is used only for scoring."""

import json
from collections import Counter, defaultdict
from contextlib import nullcontext
from dataclasses import asdict
from math import ceil
from statistics import median
from time import perf_counter, sleep

from morbitype.prediction import Predictor
from morbitype.retrieval import open_index
from morbitype.settings import settings
from morbitype.utils.logger import get_logger

CUTOFFS = (10, 20, 50)
SLICE_WEIGHTS = {"A": 75, "B": 25}


def _check_outputs(args) -> None:
    paths = [args.gold, args.db]
    for output in filter(None, (args.per_note, args.predictions)):
        if any(
            output.resolve() == path.resolve() or (output.exists() and path.exists() and output.samefile(path))
            for path in paths
        ):
            raise ValueError("Evaluation outputs must be separate from inputs, database and each other.")
        paths.append(output)
        output.parent.mkdir(parents=True, exist_ok=True)


def summarize(rows: list[dict], latency: list[float], usage: dict, ranker: str) -> dict:
    by_style = defaultdict(Counter)
    by_slice = defaultdict(Counter)
    stages = Counter(dict.fromkeys(("top3", "ranking", "retrieval"), 0))
    status = Counter(row["ranking_status"] for row in rows)
    for row in rows:
        stages[row["stage"]] += 1
        for counts in (by_style[row["style"]], by_slice[row["slice"]]):
            counts["notes"] += 1
            counts["top1"] += row["top1"]
            counts["top3"] += row["top3"]
    n = len(rows)
    return {
        "notes": n,
        "candidate_pool_recall": sum(row["gold_rank"] is not None for row in rows) / n,
        "ranking_status": dict(status),
        "fallback_frequency": 1 - status["ranked"] / n if ranker != "off" else 0,
        "usage": usage,
        "estimated_300_note_cost_usd": round(usage["charged_or_reserved_usd"] * 300 / n, 6),
        "official_score": sum(
            SLICE_WEIGHTS.get(s, 0) * (2 / 3 * st["top1"] + 1 / 3 * st["top3"]) / st["notes"]
            for s, st in by_slice.items()
        ),
        "score_denominator": sum(SLICE_WEIGHTS.get(s, 0) for s in by_slice),
        "top1": sum(row["top1"] for row in rows) / n,
        "top3": sum(row["top3"] for row in rows) / n,
        **{
            f"recall@{k}": sum(row["gold_rank"] is not None and row["gold_rank"] <= k for row in rows) / n
            for k in CUTOFFS
        },
        "outcomes": dict(stages),
        "by_style": dict(by_style),
        "p50_ms": round(median(latency), 2),
        "p95_ms": round(sorted(latency)[ceil(0.95 * n) - 1], 2),
    }


def evaluate(args, notes: list[dict]) -> dict:
    if not notes:
        raise ValueError("The evaluation file has no notes.")
    if not 0 <= args.delay_seconds <= 60:
        raise ValueError("Evaluation delay must be between zero and 60 seconds.")
    _check_outputs(args)
    rows, latency = [], []
    with (
        open_index(args.db) as connection,
        args.per_note.open("w", encoding="utf-8") if args.per_note else nullcontext() as destination,
        args.predictions.open("w", encoding="utf-8") if args.predictions else nullcontext() as predictions,
    ):
        predictor = Predictor(
            connection,
            args.model_dir,
            settings.ranker,
            mode=args.mode,
            ranker=args.ranker,
            lexical_weight=args.lexical_weight,
            semantic_weight=args.semantic_weight,
            development=settings.groq if args.ranker == "groq-dev" else None,
        )
        try:
            if args.mode in {"semantic", "hybrid", "union"} and predictor.encoder is None:
                raise ValueError("Dense evaluation requires compatible local embeddings and model files.")
            for index, note in enumerate(notes):
                if index and args.delay_seconds:
                    sleep(args.delay_seconds)
                gold = set(note["gold"])
                started = perf_counter()
                result = predictor.predict(note["text"])
                latency.append((perf_counter() - started) * 1000)
                if predictor.encoder is not None and predictor.encoder.failed:
                    raise RuntimeError("Dense evaluation failed. Refusing to mislabel lexical fallback.")
                candidates = [candidate.code for candidate in result.candidates]
                rank = next((i for i, code in enumerate(candidates, 1) if code in gold), None)
                top1 = bool(result.codes) and result.codes[0] in gold
                top3 = bool(gold.intersection(result.codes))
                row = {
                    "id": note["id"],
                    "style": note.get("style", "unknown"),
                    "slice": note.get("slice", "A"),
                    "gold": sorted(gold),
                    "candidates": candidates,
                    "candidate_details": [asdict(candidate) for candidate in result.candidates],
                    "predictions": result.codes,
                    "ranking_status": result.ranking_status,
                    "retrieval_ms": result.retrieval_ms,
                    "ranking_ms": result.ranking_ms,
                    "gold_rank": rank,
                    "stage": "top3" if top3 else ("ranking" if rank else "retrieval"),
                    "top1": top1,
                    "top3": top3,
                }
                rows.append(row)
                if destination is not None:
                    destination.write(json.dumps(row) + "\n")
                    destination.flush()
                if predictions is not None:
                    predictions.write(json.dumps({"id": note["id"], "codes": result.codes}) + "\n")
                    predictions.flush()
                if args.ranker != "off":
                    get_logger(__name__).info(
                        "Evaluation progress",
                        extra={"completed": index + 1, "total": len(notes), "ranking_status": result.ranking_status},
                    )
            usage = predictor.ranker.report()
            dense_available = predictor.encoder is not None
        finally:
            predictor.close()
    return {
        "mode": args.mode,
        "ranker": args.ranker,
        "lexical_weight": args.lexical_weight,
        "semantic_weight": args.semantic_weight,
        "dense_available": dense_available,
        **summarize(rows, latency, usage, args.ranker),
    }
