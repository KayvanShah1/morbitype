import json

import duckdb
import pytest

from morbitype.cli import main
from morbitype.knowledge import build_fts, initialize
from morbitype.retrieval import open_index, search_codes


@pytest.fixture
def artifact(tmp_path):
    taxonomy = tmp_path / "taxonomy.json"
    categories = [
        {
            "code": code,
            "uri": f"http://id.who.int/icd/release/11/mms/{entity_id}",
            "title": title,
            "chapter": "01",
            "leaf": True,
            "residual": False,
            "depth": 1,
        }
        for entity_id, code, title in (
            (1, "ZZ01", "Type 1 sample disorder"),
            (2, "ZZ02", "Type 2 sample disorder"),
            (3, "QA00", "General examination without complaint"),
        )
    ]
    taxonomy.write_text(json.dumps(categories), encoding="utf-8")
    path = tmp_path / "kb.duckdb"
    with duckdb.connect(str(path)) as connection:
        initialize(connection, taxonomy)
    return path


@pytest.fixture
def indexed(artifact):
    with duckdb.connect(
        str(artifact), config={"autoinstall_known_extensions": False, "autoload_known_extensions": False}
    ) as connection:
        try:
            connection.execute("LOAD fts")
        except duckdb.IOException:
            pytest.skip("The DuckDB FTS extension is not installed locally.")
        build_fts(connection)
    return artifact


def test_focused_query_uses_diagnosis_and_falls_back_to_full_note(indexed):
    with open_index(indexed) as connection:
        assert search_codes(connection, "History: type 1 sample disorder. Dx: type 2 sample disorder", 3)[0] == "ZZ02"
        assert (
            search_codes(connection, "Previous diagnosis: type 1 sample disorder\nAssessment: type 2", 3)[0] == "ZZ02"
        )
        assert search_codes(connection, "Type 1 sample disorder. Dx: xyzzyplugh", 3)[0] == "ZZ01"
        assert search_codes(connection, "xyzzyplugh", 3) == ["QA00"]


def test_cli_writes_incremental_unique_predictions_and_retains_prior_output(indexed, tmp_path):
    source = tmp_path / "notes.jsonl"
    source.write_text(
        '{"id":"one","text":"Type 2 sample disorder","gold":["ZZ01"]}\n'
        '{"id":"one","text":"Duplicate"}\n'
        '{"id":"blank","text":""}\n'
        '{"id":"bad-unicode","text":"Type 1 sample disorder\\ud800"}\n'
        "malformed\n",
        encoding="utf-8",
    )
    output = tmp_path / "results" / "predictions.jsonl"
    assert main([str(source), str(output), "--db", str(indexed)]) == 1
    first, second, third = [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()]
    assert first["id"] == "one"
    assert first["codes"][0] == "ZZ02"
    assert len(first["codes"]) == len(set(first["codes"])) <= 3
    assert second == {"id": "blank", "codes": ["QA00"]}
    assert third["id"] == "bad-unicode" and third["codes"][0] == "ZZ01"


def test_cli_rejects_missing_index_before_opening_output(artifact, tmp_path):
    source = tmp_path / "notes.jsonl"
    output = tmp_path / "predictions.jsonl"
    output.write_text("keep this", encoding="utf-8")
    assert main([str(source), str(output), "--db", str(artifact)]) == 1
    assert output.read_text(encoding="utf-8") == "keep this"


def test_cli_refuses_output_hard_link_to_input(artifact, tmp_path):
    source = tmp_path / "notes.jsonl"
    output = tmp_path / "predictions.jsonl"
    source.write_text('{"id":"one","text":"note"}\n', encoding="utf-8")
    output.hardlink_to(source)
    with pytest.raises(SystemExit, match="2"):
        main([str(source), str(output), "--db", str(artifact)])
    assert output.read_text(encoding="utf-8") == '{"id":"one","text":"note"}\n'


def test_embedding_resume_compatibility_and_native_cosine(indexed, monkeypatch, tmp_path):
    import numpy as np

    from morbitype.embeddings import build_embeddings, validate_embeddings

    encoded_texts = []

    class Encoder:
        def __init__(self, directory):
            pass

        def encode(self, texts, *, passage=False):
            encoded_texts.extend(texts)
            vectors = np.zeros((len(texts), 384), dtype=np.float32)
            vectors[:, 0] = 1
            return vectors

    monkeypatch.setattr("morbitype.embeddings.E5Encoder", Encoder)
    with duckdb.connect(str(indexed)) as connection:
        build_embeddings(connection, tmp_path, batch_size=2)
        assert len(encoded_texts) == 3
        build_embeddings(connection, tmp_path)
        assert len(encoded_texts) == 3
        connection.execute("UPDATE embedding_manifest SET complete = false")
        connection.execute("DELETE FROM embeddings WHERE code = 'ZZ01'")
        build_embeddings(connection, tmp_path)
        assert len(encoded_texts) == 4
        validate_embeddings(connection)
    with open_index(indexed) as connection:
        assert search_codes(connection, "note", 3, mode="semantic", encoder=Encoder(tmp_path)) == [
            "QA00",
            "ZZ01",
            "ZZ02",
        ]
    with duckdb.connect(str(indexed)) as connection:
        connection.execute("UPDATE search_documents SET search_text = 'Changed' WHERE code = 'ZZ01'")
        with pytest.raises(ValueError, match="corpus"):
            validate_embeddings(connection)


def test_hybrid_fusion_and_inference_fallback(indexed):
    from morbitype.retrieval import fuse_rankings

    assert fuse_rankings(["ZZ01", "ZZ02", "ZZ02"], ["ZZ02", "QA00"], 3) == ["ZZ02", "ZZ01", "QA00"]

    class FailingEncoder:
        def encode(self, texts):
            raise RuntimeError("Model unavailable")

    encoder = FailingEncoder()
    with open_index(indexed) as connection:
        lexical = search_codes(connection, "Type 2 sample disorder", 3)
        assert search_codes(connection, "Type 2 sample disorder", 3, mode="hybrid", encoder=encoder) == lexical
        assert encoder.failed
