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

from morbitype.retrieval import open_index, search_codes


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True, type=Path)
    parser.add_argument("--gold", required=True, type=Path)
    parser.add_argument("--per-note", type=Path, help="Write ranked candidates and failure stages as JSONL")
    args = parser.parse_args()

    notes = load_jsonl(args.gold)
    if not notes:
        parser.error("The evaluation file has no notes.")

    cutoffs = (10, 20, 50)
    hits = dict.fromkeys(cutoffs, 0)
    latency = []
    errors = Counter(dict.fromkeys(("top3", "ranking", "retrieval"), 0))
    by_style = defaultdict(Counter)
    if args.per_note:
        if any(
            args.per_note.resolve() == path.resolve()
            or (args.per_note.exists() and path.exists() and args.per_note.samefile(path))
            for path in (args.gold, args.db)
        ):
            parser.error("Per-note output must be separate from the gold file and knowledge base.")
        args.per_note.parent.mkdir(parents=True, exist_ok=True)
    with (
        open_index(args.db) as connection,
        args.per_note.open("w", encoding="utf-8") if args.per_note else nullcontext() as destination,
    ):
        for note in notes:
            gold = {norm(code) for code in note["gold"]}
            started = perf_counter()
            candidates = search_codes(connection, note["text"], limit=max(cutoffs))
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

    print(
        json.dumps(
            {
                "notes": len(notes),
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
