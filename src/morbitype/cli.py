"""Predict ICD-11 MMS codes for a JSONL file using local DuckDB FTS."""

import argparse
import json
from pathlib import Path

import duckdb

from morbitype.knowledge import DATABASE_FILENAME
from morbitype.retrieval import load_encoder, open_index, search_codes
from morbitype.settings import settings
from morbitype.utils.logger import get_logger
from morbitype.utils.operation import OperationLogContext


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="JSONL notes")
    parser.add_argument("output", type=Path, help="JSONL predictions")
    parser.add_argument("--db", type=Path, default=settings.artifacts_dir / DATABASE_FILENAME)
    parser.add_argument("--mode", choices=("lexical", "semantic", "hybrid"), default="lexical")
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
    try:
        with open_index(args.db) as connection, args.input.open(encoding="utf-8-sig") as source:
            encoder = load_encoder(connection, args.model_dir) if args.mode != "lexical" else None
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
                    codes = search_codes(
                        connection, text if isinstance(text, str) else "", limit=3, mode=args.mode, encoder=encoder
                    )
                    destination.write(json.dumps({"id": note_id, "codes": codes}) + "\n")
                    destination.flush()
                    seen.add(note_id)
    except (OSError, ValueError, duckdb.Error) as error:
        logger.error("%s", error, extra=operation.completed_extra(notes=len(seen)))
        return 1
    logger.info("Predictions written", extra=operation.completed_extra(notes=len(seen)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
