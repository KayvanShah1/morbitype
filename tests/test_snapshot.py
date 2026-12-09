import gzip
import json

import duckdb
import pytest

from data_integration.enrichment import normalize_entity
from data_integration.snapshot import export_snapshot, import_snapshot
from morbitype.knowledge import MMS_RELEASE, MMS_ROOT, initialize


def test_snapshot_roundtrip_and_atomic_rejection(tmp_path):
    taxonomy = tmp_path / "taxonomy.json"
    uri = f"{MMS_ROOT}/11"
    taxonomy.write_text(
        json.dumps(
            [
                {
                    "code": "ZZ01",
                    "title": "Sample disorder",
                    "uri": uri,
                    "chapter": "01",
                    "depth": 1,
                    "leaf": True,
                    "residual": False,
                }
            ]
        ),
        encoding="utf-8",
    )
    root = {"@id": MMS_ROOT, "releaseId": MMS_RELEASE, "title": {"@value": "MMS"}, "child": [uri]}
    payload = {
        "@id": uri,
        "code": "ZZ01",
        "title": {"@value": "Sample disorder"},
        "classKind": "category",
        "parent": [MMS_ROOT],
        "definition": {"@value": "Example definition"},
        "synonym": [{"label": {"@value": "Example synonym"}}],
    }
    archive = tmp_path / "snapshot.jsonl.gz"
    with duckdb.connect() as source, duckdb.connect() as target:
        initialize(source, taxonomy)
        initialize(target, taxonomy)
        for identity, code, raw in ((MMS_ROOT, None, root), (uri, "ZZ01", payload)):
            entity, terms = normalize_entity(identity, code, raw)
            source.execute("INSERT INTO who_entities SELECT unnest(?, recursive := true)", [[entity]])
            if terms:
                source.execute("INSERT INTO who_terms SELECT unnest(?, recursive := true)", [terms])
        export_snapshot(source, archive)
        import_snapshot(target, archive)
        query = "SELECT uri, fetched_at, payload FROM who_entities ORDER BY uri"
        assert target.execute(query).fetchall() == source.execute(query).fetchall()
        assert (
            target.execute("SELECT * FROM search_content").fetchall()
            == source.execute("SELECT * FROM search_content").fetchall()
        )
        with pytest.raises(ValueError, match="fresh"):
            import_snapshot(target, archive)
    with gzip.open(archive, "rt", encoding="utf-8") as stream:
        lines = stream.readlines()
    with gzip.open(archive, "wt", encoding="utf-8") as stream:
        stream.writelines(lines[:-1])
    with duckdb.connect() as target:
        initialize(target, taxonomy)
        with pytest.raises(ValueError, match="cover"):
            import_snapshot(target, archive)
        assert target.execute("SELECT count(*) FROM who_entities").fetchone() == (0,)
