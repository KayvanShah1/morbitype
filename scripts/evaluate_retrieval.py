"""Evaluate retrieval pools and optional clinical ranking without sending gold labels to inference."""

import argparse
import json
from collections import Counter, defaultdict
from contextlib import nullcontext
from dataclasses import asdict
from math import ceil
from pathlib import Path
from statistics import median
from time import perf_counter, sleep

from score import load_jsonl, norm

from morbitype.prediction import Predictor
from morbitype.retrieval import open_index
from morbitype.settings import settings
from morbitype.utils.logger import get_logger


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True, type=Path)
    parser.add_argument("--gold", required=True, type=Path)
    parser.add_argument("--per-note", type=Path, help="Write ranked candidates and failure stages as JSONL")
    parser.add_argument("--mode", choices=("auto", "lexical", "semantic", "hybrid", "union"), default="lexical")
    parser.add_argument("--model-dir", type=Path, default=settings.model_dir)
    parser.add_argument("--predictions", type=Path, help="Write top-three predictions for the official scorer")
    parser.add_argument("--ranker", choices=("auto", "off", "groq-dev"), default="off")
    parser.add_argument("--lexical-weight", type=float, default=1.0)
    parser.add_argument("--semantic-weight", type=float, default=1.0)
    parser.add_argument("--delay-seconds", type=float, default=0, help="Evaluation pacing outside measured latency")
    args = parser.parse_args()

    notes = load_jsonl(args.gold)
    if not notes:
        parser.error("The evaluation file has no notes.")

    cutoffs = (10, 20, 50)
    hits = dict.fromkeys(cutoffs, 0)
    latency = []
    errors = Counter(dict.fromkeys(("top3", "ranking", "retrieval"), 0))
    by_style = defaultdict(Counter)
    ranking_status = Counter()
    pool_hits = top1_hits = top3_hits = 0
    official = defaultdict(Counter)
    for output in filter(None, (args.per_note, args.predictions)):
        if any(
            output.resolve() == path.resolve() or (output.exists() and path.exists() and output.samefile(path))
            for path in (args.gold, args.db)
        ):
            parser.error("Per-note output must be separate from the gold file and knowledge base.")
        output.parent.mkdir(parents=True, exist_ok=True)
    if (
        args.per_note
        and args.predictions
        and (
            args.per_note.resolve() == args.predictions.resolve()
            or (args.per_note.exists() and args.predictions.exists() and args.per_note.samefile(args.predictions))
        )
    ):
        parser.error("Prediction output must differ from candidate output.")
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
        if args.mode in {"semantic", "hybrid", "union"} and predictor.encoder is None:
            parser.error("Dense evaluation requires compatible local embeddings and model files.")
        if args.delay_seconds < 0 or args.delay_seconds > 60:
            parser.error("Evaluation delay must be between zero and 60 seconds")
        for index, note in enumerate(notes):
            if index and args.delay_seconds:
                sleep(args.delay_seconds)
            gold = {norm(code) for code in note["gold"]}
            started = perf_counter()
            result = predictor.predict(note["text"])
            candidates = [candidate.code for candidate in result.candidates]
            codes = result.codes
            if predictor.encoder is not None and predictor.encoder.failed:
                raise RuntimeError("Dense evaluation failed. Refusing to mislabel lexical fallback.")
            latency.append((perf_counter() - started) * 1000)
            ranking_status[result.ranking_status] += 1
            top1 = bool(codes) and codes[0] in gold
            top3 = bool(gold.intersection(codes))
            top1_hits += top1
            top3_hits += top3
            pool_hits += bool(gold.intersection(candidates))
            slice_stats = official[note.get("slice", "A")]
            slice_stats["notes"] += 1
            slice_stats["top1"] += top1
            slice_stats["top3"] += top3
            rank = next((rank for rank, code in enumerate(candidates, 1) if code in gold), None)
            stage = "top3" if top3 else ("ranking" if rank else "retrieval")
            errors[stage] += 1
            style = by_style[note.get("style", "unknown")]
            style["notes"] += 1
            style["top1"] += top1
            style["top3"] += top3
            for cutoff in cutoffs:
                hits[cutoff] += bool(gold.intersection(candidates[:cutoff]))
            if destination is not None:
                destination.write(
                    json.dumps(
                        {
                            "id": note["id"],
                            "style": note.get("style", "unknown"),
                            "gold": sorted(gold),
                            "candidates": candidates,
                            "candidate_details": [asdict(candidate) for candidate in result.candidates],
                            "predictions": codes,
                            "ranking_status": result.ranking_status,
                            "retrieval_ms": result.retrieval_ms,
                            "ranking_ms": result.ranking_ms,
                            "gold_rank": rank,
                            "stage": stage,
                        }
                    )
                    + "\n"
                )
                destination.flush()
            if predictions is not None:
                predictions.write(json.dumps({"id": note["id"], "codes": codes}) + "\n")
                predictions.flush()
            if args.ranker != "off":
                get_logger(__name__).info(
                    "Evaluation progress",
                    extra={"completed": index + 1, "total": len(notes), "ranking_status": result.ranking_status},
                )

        usage = predictor.ranker.report()
        predictor.close()
    print(
        json.dumps(
            {
                "notes": len(notes),
                "mode": args.mode,
                "ranker": args.ranker,
                "lexical_weight": args.lexical_weight,
                "semantic_weight": args.semantic_weight,
                "candidate_pool_recall": pool_hits / len(notes),
                "ranking_status": dict(ranking_status),
                "fallback_frequency": 1 - ranking_status["ranked"] / len(notes) if args.ranker != "off" else 0,
                "usage": usage,
                "estimated_300_note_cost_usd": round(usage["charged_or_reserved_usd"] * 300 / len(notes), 6),
                "official_score": sum(
                    {"A": 75, "B": 25}.get(s, 0) * (2 / 3 * st["top1"] + 1 / 3 * st["top3"]) / st["notes"]
                    for s, st in official.items()
                ),
                "score_denominator": sum({"A": 75, "B": 25}.get(s, 0) for s in official),
                "top1": top1_hits / len(notes),
                "top3": top3_hits / len(notes),
                **{f"recall@{cutoff}": hits[cutoff] / len(notes) for cutoff in cutoffs},
                "outcomes": dict(errors),
                "by_style": dict(by_style),
                "p50_ms": round(median(latency), 2),
                "p95_ms": round(sorted(latency)[ceil(0.95 * len(latency)) - 1], 2),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
