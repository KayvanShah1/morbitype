"""Local revision-pinned E5 inference. Never downloads model files."""

import hashlib
from pathlib import Path

import numpy as np
import openvino as ov
from tokenizers import Tokenizer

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


def file_hash(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


class E5Encoder:
    """Own a compiled local model and tokenizer. Construction never downloads files."""

    def __init__(self, directory: Path, device: str = "CPU"):
        self.failed = False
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
