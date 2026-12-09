"""Measure lexical candidate recall and warm retrieval latency on labeled notes."""

import argparse
import json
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
    args = parser.parse_args()

    notes = load_jsonl(args.gold)
    if not notes:
        parser.error("The evaluation file has no notes.")

    cutoffs = (10, 20, 50)
    hits = dict.fromkeys(cutoffs, 0)
    latency = []
    with open_index(args.db) as connection:
        for note in notes:
            gold = {norm(code) for code in note["gold"]}
            started = perf_counter()
            candidates = search_codes(connection, note["text"], limit=max(cutoffs))
            latency.append((perf_counter() - started) * 1000)
            for cutoff in cutoffs:
                hits[cutoff] += bool(gold.intersection(candidates[:cutoff]))

    print(
        json.dumps(
            {
                "notes": len(notes),
                **{f"recall@{cutoff}": hits[cutoff] / len(notes) for cutoff in cutoffs},
                "p50_ms": round(median(latency), 2),
                "p95_ms": round(sorted(latency)[ceil(0.95 * len(latency)) - 1], 2),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
