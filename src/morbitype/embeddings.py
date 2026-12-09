"""Build-time model download and resumable DuckDB corpus encoding."""

import argparse
import hashlib
import json
import urllib.request
from itertools import batched
from pathlib import Path

import duckdb

from morbitype.encoder import DESCRIPTOR, FILES, MODEL_ID, REVISION, E5Encoder, file_hash
from morbitype.knowledge import validate_manifest
from morbitype.settings import settings
from morbitype.sql_templates import load_queries
from morbitype.utils.logger import get_logger

_SQL = load_queries("morbitype", "embeddings.sql.jinja")


def download_model(directory: Path) -> None:
    """Build-time download. Verify every file before installing it locally."""
    directory.mkdir(parents=True, exist_ok=True)
    for remote, expected in FILES.items():
        target = directory / Path(remote).name
        if target.is_file() and file_hash(target) == expected:
            continue
        partial = target.with_suffix(target.suffix + ".part")
        with (
            urllib.request.urlopen(
                f"https://huggingface.co/{MODEL_ID}/resolve/{REVISION}/{remote}", timeout=60
            ) as source,
            partial.open("wb") as destination,
        ):
            while chunk := source.read(1024 * 1024):
                destination.write(chunk)
        if file_hash(partial) != expected:
            raise ValueError(f"Model checksum mismatch for {remote}")
        partial.replace(target)


def corpus_fingerprint(connection: duckdb.DuckDBPyConnection) -> tuple[list[tuple[str, str]], str]:
    rows = connection.execute(_SQL.corpus).fetchall()
    fingerprint = hashlib.sha256(json.dumps(rows, ensure_ascii=False).encode("utf-8")).hexdigest()
    return rows, fingerprint


def validate_embeddings(connection: duckdb.DuckDBPyConnection, *, require_complete: bool = True) -> None:
    if not connection.execute(_SQL.manifest_exists).fetchone()[0]:
        raise ValueError("Embeddings are missing")
    rows, fingerprint = corpus_fingerprint(connection)
    manifests = connection.execute(_SQL.read_manifest).fetchall()
    if len(manifests) != 1:
        raise ValueError("Invalid embedding manifest")
    descriptor, stored_hash, complete = manifests[0]
    if json.loads(descriptor) != DESCRIPTOR or stored_hash != fingerprint or (require_complete and not complete):
        raise ValueError("Embeddings do not match the model or corpus")
    if connection.execute(_SQL.validate_vectors).fetchone()[0] != len(rows) or connection.execute(
        _SQL.vector_count
    ).fetchone()[0] != len(rows):
        raise ValueError("Embeddings are incomplete or invalid")


def build_embeddings(
    connection: duckdb.DuckDBPyConnection, directory: Path, *, batch_size: int = 32, rebuild: bool = False
) -> None:
    validate_manifest(connection)
    rows, fingerprint = corpus_fingerprint(connection)
    connection.execute(_SQL.create_tables)
    manifest = connection.execute(_SQL.read_manifest).fetchall()
    if rebuild:
        connection.execute(_SQL.clear)
        manifest = []
    if manifest:
        if len(manifest) != 1 or json.loads(manifest[0][0]) != DESCRIPTOR or manifest[0][1] != fingerprint:
            raise ValueError("Model or corpus changed. Use --rebuild to replace embeddings.")
        if manifest[0][2]:
            validate_embeddings(connection)
            return
    else:
        connection.execute(_SQL.start_manifest, [json.dumps(DESCRIPTOR), fingerprint])
    encoder = E5Encoder(directory)
    existing = {row[0] for row in connection.execute(_SQL.codes).fetchall()}
    pending = sorted(
        ((code, text) for code, text in rows if code not in existing), key=lambda row: (len(row[1]), row[0])
    )
    logger = get_logger(__name__)
    for batch in batched(pending, batch_size):
        vectors = encoder.encode([text for _, text in batch], passage=True)
        records = [{"code": code, "vector": vector.tolist()} for (code, _), vector in zip(batch, vectors, strict=True)]
        connection.execute(_SQL.insert_batch, [records])
        existing.update(code for code, _ in batch)
        if len(existing) % (batch_size * 10) < batch_size or len(existing) == len(rows):
            logger.info("Corpus embedding progress", extra={"encoded": len(existing), "total": len(rows)})
    connection.begin()
    try:
        validate_embeddings(connection, require_complete=False)
        connection.execute(_SQL.complete)
        connection.commit()
    except Exception:
        connection.rollback()
        raise


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", type=Path, default=settings.model_dir)
    parser.add_argument("--download", action="store_true", help="Download pinned model files during build")
    parser.add_argument("--db", type=Path)
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument("--rebuild", action="store_true")
    args = parser.parse_args()
    if args.batch_size < 1:
        parser.error("Batch size must be positive")
    if args.download:
        download_model(args.model_dir)
    if args.db:
        if not args.db.is_file():
            parser.error("Knowledge base does not exist")
        with duckdb.connect(str(args.db)) as connection:
            build_embeddings(connection, args.model_dir, batch_size=args.batch_size, rebuild=args.rebuild)


if __name__ == "__main__":
    main()
