"""Measure lexical candidate recall and warm retrieval latency on labeled notes."""

import argparse
import json
from collections import Counter, defaultdict
from contextlib import nullcontext
from math import ceil
from pathlib import Path
from statistics import median
from time import perf_counter

from score import load_jsonl, norm

from morbitype.retrieval import load_encoder, open_index, search_codes
from morbitype.settings import settings


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True, type=Path)
    parser.add_argument("--gold", required=True, type=Path)
    parser.add_argument("--per-note", type=Path, help="Write ranked candidates and failure stages as JSONL")
    parser.add_argument("--mode", choices=("lexical", "semantic", "hybrid"), default="lexical")
    parser.add_argument("--model-dir", type=Path, default=settings.model_dir)
    parser.add_argument("--predictions", type=Path, help="Write top-three predictions for the official scorer")
    args = parser.parse_args()

    notes = load_jsonl(args.gold)
    if not notes:
        parser.error("The evaluation file has no notes.")

    cutoffs = (10, 20, 50)
    hits = dict.fromkeys(cutoffs, 0)
    latency = []
    errors = Counter(dict.fromkeys(("top3", "ranking", "retrieval"), 0))
    by_style = defaultdict(Counter)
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
        encoder = load_encoder(connection, args.model_dir) if args.mode != "lexical" else None
        if args.mode != "lexical" and encoder is None:
            parser.error("Dense evaluation requires compatible local embeddings and model files.")
        for note in notes:
            gold = {norm(code) for code in note["gold"]}
            started = perf_counter()
            candidates = search_codes(connection, note["text"], limit=max(cutoffs), mode=args.mode, encoder=encoder)
            if encoder is not None and getattr(encoder, "failed", False):
                raise RuntimeError("Dense evaluation failed. Refusing to report lexical fallback as dense results.")
            latency.append((perf_counter() - started) * 1000)
            rank = next((rank for rank, code in enumerate(candidates, 1) if code in gold), None)
            stage = "top3" if rank is not None and rank <= 3 else ("ranking" if rank else "retrieval")
            errors[stage] += 1
            style = by_style[note.get("style", "unknown")]
            style["notes"] += 1
            style["top1"] += rank == 1
            style["top3"] += stage == "top3"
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
                            "gold_rank": rank,
                            "stage": stage,
                        }
                    )
                    + "\n"
                )
                destination.flush()
            if predictions is not None:
                predictions.write(json.dumps({"id": note["id"], "codes": candidates[:3]}) + "\n")
                predictions.flush()

    print(
        json.dumps(
            {
                "notes": len(notes),
                "mode": args.mode,
                "top1": sum(counts["top1"] for counts in by_style.values()) / len(notes),
                "top3": errors["top3"] / len(notes),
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
