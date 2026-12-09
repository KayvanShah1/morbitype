"""Run retrieval and clinical ranking evaluation using the official gold normalization."""

import argparse
import json
from pathlib import Path

from score import load_jsonl, norm

from morbitype.evaluation import evaluate
from morbitype.settings import settings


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
    for note in notes:
        note["gold"] = sorted({norm(code) for code in note["gold"]})
    try:
        result = evaluate(args, notes)
    except ValueError as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
