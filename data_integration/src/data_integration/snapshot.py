"""Export cached WHO responses and restore them without network access."""

import gzip
import json
from datetime import datetime
from itertools import batched
from pathlib import Path

from data_integration.enrichment import normalize_entity
from morbitype.knowledge import LANGUAGE, MMS_RELEASE, MMS_ROOT, mms_uri, validate_manifest
from morbitype.sql_templates import load_queries

_SQL = load_queries("data_integration", "enrichment.sql.jinja")


def validate_snapshot(connection) -> None:
    """Require every supplied category and a hierarchy rooted at the release."""
    if connection.execute(
        """
        SELECT count(*) FROM categories c LEFT JOIN who_entities e USING (uri)
        WHERE e.code IS DISTINCT FROM c.code OR e.class_kind IS DISTINCT FROM 'category'
        """
    ).fetchone()[0]:
        raise ValueError("WHO snapshot does not cover the supplied taxonomy")
    root = connection.execute("SELECT parent_uris FROM who_entities WHERE uri = ?", [MMS_ROOT]).fetchone()
    if root != ([],):
        raise ValueError("WHO snapshot has no valid release root")
    reachable, total = connection.execute(
        """
        WITH RECURSIVE reachable(uri) AS (
            SELECT uri FROM who_entities WHERE uri = ?
            UNION
            SELECT child_uri FROM hierarchy JOIN reachable ON parent_uri = uri
        )
        SELECT (SELECT count(*) FROM reachable), (SELECT count(*) FROM who_entities)
        """,
        [MMS_ROOT],
    ).fetchone()
    if reachable != total:
        raise ValueError("WHO snapshot has an incomplete or cyclic hierarchy")


def export_snapshot(connection, output: Path) -> None:
    """Copy source JSON-LD and original fetch times, not local database state."""
    fingerprint = validate_manifest(connection)
    validate_snapshot(connection)
    header = {"release": MMS_RELEASE, "language": LANGUAGE, "taxonomy_sha256": fingerprint}
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_name(output.name + ".part")
    with gzip.open(temporary, "wt", encoding="utf-8") as stream:
        stream.write(json.dumps(header) + "\n")
        for uri, fetched_at, payload in connection.execute(
            "SELECT uri, fetched_at, payload FROM who_entities ORDER BY uri"
        ).fetchall():
            row = {"uri": uri, "fetched_at": fetched_at.isoformat(), "payload": json.loads(payload)}
            stream.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")
    temporary.replace(output)


def import_snapshot(connection, source: Path) -> None:
    """Restore a complete archive atomically into a fresh initialized database."""
    fingerprint = validate_manifest(connection)
    if connection.execute("SELECT count(*) FROM who_entities").fetchone()[0]:
        raise ValueError("Import requires a fresh title-only database")
    expected = dict(connection.execute(_SQL.category_codes).fetchall())
    with gzip.open(source, "rt", encoding="utf-8") as stream:
        header = json.loads(stream.readline())
        if header != {"release": MMS_RELEASE, "language": LANGUAGE, "taxonomy_sha256": fingerprint}:
            raise ValueError("WHO snapshot release, language or taxonomy does not match")
        connection.begin()
        try:
            for batch in batched(stream, 64):
                entities, terms = [], []
                for line in batch:
                    row = json.loads(line)
                    uri = mms_uri(row["uri"])
                    entity, entity_terms = normalize_entity(uri, expected.get(uri), row["payload"])
                    fetched_at = datetime.fromisoformat(row["fetched_at"])
                    if fetched_at.tzinfo is None:
                        raise ValueError("WHO snapshot timestamp has no timezone")
                    entity["fetched_at"] = fetched_at
                    entities.append(entity)
                    terms.extend(entity_terms)
                connection.execute(_SQL.insert_entities, [entities])
                if terms:
                    connection.execute(_SQL.insert_terms, [terms])
            validate_snapshot(connection)
            connection.commit()
        except BaseException:
            connection.rollback()
            raise
