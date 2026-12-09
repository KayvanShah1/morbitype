"""Pinned E5 OpenVINO inference and resumable DuckDB corpus encoding."""

import argparse
import hashlib
import json
import urllib.request
from itertools import batched
from pathlib import Path

import duckdb
import numpy as np
import openvino as ov
from tokenizers import Tokenizer

from morbitype.knowledge import validate_manifest
from morbitype.settings import settings
from morbitype.sql_templates import load_queries
from morbitype.utils.logger import get_logger

MODEL_ID = "intfloat/multilingual-e5-small"
REVISION = "614241f622f53c4eeff9890bdc4f31cfecc418b3"
FILES = {
    "openvino/openvino_model.xml": "d5268b47f8d05ca885ffbc77f136c3406ac6acdf85c482caec66eebab7fa5176",
    "openvino/openvino_model.bin": "22f5a10ec005a1606ec42758dedd52b59dfcb6e3d85de0b6b86946d0bc6cf232",
    "tokenizer.json": "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39",
}
DESCRIPTOR = {
    "model": MODEL_ID,
    "revision": REVISION,
    "files": FILES,
    "dimension": 384,
    "max_length": 512,
    "pooling": "attention-mask-mean",
    "normalization": "l2",
    "query_prefix": "query: ",
    "passage_prefix": "passage: ",
    "precision": "f32",
}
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


def file_hash(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


class E5Encoder:
    """Own a compiled local model and tokenizer. Construction never downloads files."""

    def __init__(self, directory: Path, device: str = "CPU"):
        for remote, expected in FILES.items():
            if file_hash(directory / Path(remote).name) != expected:
                raise ValueError(f"Model checksum mismatch for {remote}")
        self.tokenizer = Tokenizer.from_file(str(directory / "tokenizer.json"))
        self.tokenizer.enable_truncation(max_length=512)
        self.tokenizer.enable_padding(pad_id=1, pad_token="<pad>")
        core = ov.Core()
        config = {"INFERENCE_PRECISION_HINT": "f32"}
        if device == "CPU":
            config.update({"INFERENCE_NUM_THREADS": 8, "NUM_STREAMS": 1})
        self.model = core.compile_model(str(directory / "openvino_model.xml"), device, config)
        self.device = device

    def encode(self, texts: list[str], *, passage: bool = False) -> np.ndarray:
        if not texts:
            return np.empty((0, 384), dtype=np.float32)
        prefix = DESCRIPTOR["passage_prefix" if passage else "query_prefix"]
        encoded = self.tokenizer.encode_batch([prefix + text for text in texts])
        inputs = {
            "input_ids": np.array([item.ids for item in encoded], dtype=np.int64),
            "attention_mask": np.array([item.attention_mask for item in encoded], dtype=np.int64),
            "token_type_ids": np.zeros((len(encoded), len(encoded[0].ids)), dtype=np.int64),
        }
        result = self.model({port.any_name: inputs[port.any_name] for port in self.model.inputs})
        hidden = np.asarray(result[self.model.output(0)], dtype=np.float32)
        mask = inputs["attention_mask"][..., None]
        vectors = (hidden * mask).sum(axis=1) / mask.sum(axis=1)
        norms = np.linalg.norm(vectors, axis=1, keepdims=True)
        if vectors.shape != (len(texts), 384) or not np.isfinite(vectors).all() or np.any(norms == 0):
            raise ValueError("Invalid E5 model output")
        return np.asarray(vectors / norms, dtype=np.float32)


def corpus_fingerprint(connection: duckdb.DuckDBPyConnection) -> tuple[list[tuple[str, str]], str]:
    rows = connection.execute(_SQL.corpus).fetchall()
    fingerprint = hashlib.sha256(json.dumps(rows, ensure_ascii=False).encode("utf-8")).hexdigest()
    return rows, fingerprint


def validate_embeddings(connection: duckdb.DuckDBPyConnection) -> None:
    if not connection.execute(_SQL.manifest_exists).fetchone()[0]:
        raise ValueError("Embeddings are missing")
    rows, fingerprint = corpus_fingerprint(connection)
    manifests = connection.execute(_SQL.read_manifest).fetchall()
    if len(manifests) != 1:
        raise ValueError("Invalid embedding manifest")
    descriptor, stored_hash, complete = manifests[0]
    if json.loads(descriptor) != DESCRIPTOR or stored_hash != fingerprint or not complete:
        raise ValueError("Embeddings do not match the model or corpus")
    if connection.execute(_SQL.validate_vectors).fetchone()[0] != len(rows):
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
    connection.execute(_SQL.complete)
    validate_embeddings(connection)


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
