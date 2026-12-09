"""Predict ICD-11 MMS codes for a JSONL file using local DuckDB FTS."""

import argparse
import json
from pathlib import Path

import duckdb

from morbitype.knowledge import DATABASE_FILENAME
from morbitype.prediction import Predictor
from morbitype.retrieval import open_index
from morbitype.settings import settings
from morbitype.utils.logger import get_logger
from morbitype.utils.operation import OperationLogContext


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="JSONL notes")
    parser.add_argument("output", type=Path, help="JSONL predictions")
    parser.add_argument("--db", type=Path, default=settings.artifacts_dir / DATABASE_FILENAME)
    parser.add_argument("--mode", choices=("auto", "lexical", "semantic", "hybrid", "union"), default="auto")
    parser.add_argument(
        "--ranker", choices=("auto", "off"), default="auto", help="Use configured hosted ranker or stay offline"
    )
    parser.add_argument("--lexical-weight", type=float, default=1.0)
    parser.add_argument("--semantic-weight", type=float, default=1.0)
    parser.add_argument("--model-dir", type=Path, default=settings.model_dir)
    args = parser.parse_args(argv)
    args.output = args.output.resolve()
    if any(
        args.output == path.resolve() or (args.output.exists() and path.exists() and args.output.samefile(path))
        for path in (args.input, args.db)
    ):
        parser.error("Output must be separate from the notes and knowledge base.")

    logger = get_logger(__name__)
    operation = OperationLogContext("predict")
    seen = set()
    predictor = None
    try:
        with open_index(args.db) as connection, args.input.open(encoding="utf-8-sig") as source:
            predictor = Predictor(
                connection,
                args.model_dir,
                settings.ranker,
                mode=args.mode,
                ranker=args.ranker,
                lexical_weight=args.lexical_weight,
                semantic_weight=args.semantic_weight,
            )
            args.output.parent.mkdir(parents=True, exist_ok=True)
            with args.output.open("w", encoding="utf-8") as destination:
                for line_number, line in enumerate(source, 1):
                    if not line.strip():
                        continue
                    try:
                        note = json.loads(line)
                    except json.JSONDecodeError:
                        raise ValueError(f"Invalid JSON on input line {line_number}.") from None
                    note_id = note.get("id") if isinstance(note, dict) else None
                    if type(note_id) not in (str, int):
                        raise ValueError(f"Invalid ID on input line {line_number}.")
                    if note_id in seen:
                        continue
                    text = note.get("text")
                    codes = predictor.predict(text if isinstance(text, str) else "").codes
                    destination.write(json.dumps({"id": note_id, "codes": codes}) + "\n")
                    destination.flush()
                    seen.add(note_id)
    except (OSError, ValueError, duckdb.Error) as error:
        logger.error("%s", error, extra=operation.completed_extra(notes=len(seen)))
        return 1
    finally:
        if predictor is not None:
            predictor.close()
    logger.info("Clinical ranking usage", extra=predictor.ranker.report())
    logger.info("Predictions written", extra=operation.completed_extra(notes=len(seen)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
