"""Schema and build operations for the local ICD-11 MMS knowledge base."""

import hashlib
import json
import re
from pathlib import Path

from duckdb import DuckDBPyConnection

MMS_RELEASE = "2026-01"
LANGUAGE = "en"
API_VERSION = "v2"
MMS_ROOT = f"https://id.who.int/icd/release/11/{MMS_RELEASE}/mms"
SCHEMA_VERSION = 2
_MMS_URI = re.compile(
    rf"https?://id\.who\.int/icd/release/11/(?:(?P<release>{MMS_RELEASE})/)?mms"
    r"(?P<suffix>/[0-9]+(?:/(?:other|unspecified))?)?"
)


def mms_uri(uri: str, *, supplied: bool = False) -> str:
    """Canonicalize an MMS identifier while enforcing its host, release and path."""
    match = _MMS_URI.fullmatch(uri)
    if not match or (not supplied and not match["release"]) or (supplied and not match["suffix"]):
        raise ValueError("Expected an ICD-11 MMS 2026-01 entity URI")
    return MMS_ROOT + (match["suffix"] or "")


_HIERARCHY_QUERY = "SELECT unnest(parent_uris) AS parent_uri, uri AS child_uri FROM who_entities"

_SCHEMA = f"""
CREATE TABLE kb_manifest (
    schema_version INTEGER PRIMARY KEY,
    release VARCHAR NOT NULL,
    language VARCHAR NOT NULL,
    api_version VARCHAR NOT NULL,
    taxonomy_file VARCHAR NOT NULL,
    taxonomy_sha256 VARCHAR NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT current_timestamp
);
CREATE TABLE categories (
    code VARCHAR PRIMARY KEY CHECK (regexp_full_match(code, '[A-Z0-9]+([.][A-Z0-9]+)?')),
    uri VARCHAR UNIQUE NOT NULL,
    supplied_uri VARCHAR NOT NULL,
    title VARCHAR NOT NULL CHECK (length(trim(title)) > 0),
    chapter VARCHAR NOT NULL CHECK (chapter BETWEEN '01' AND '26' AND length(chapter) = 2),
    leaf BOOLEAN NOT NULL,
    residual BOOLEAN NOT NULL,
    depth INTEGER NOT NULL CHECK (depth >= 0)
);
CREATE TABLE who_entities (
    uri VARCHAR PRIMARY KEY,
    code VARCHAR,
    class_kind VARCHAR NOT NULL,
    title VARCHAR NOT NULL,
    definition VARCHAR,
    long_definition VARCHAR,
    fully_specified_name VARCHAR,
    coding_note VARCHAR,
    foundation_uri VARCHAR,
    parent_uris VARCHAR[] NOT NULL,
    child_uris VARCHAR[] NOT NULL,
    fetched_at TIMESTAMPTZ NOT NULL,
    payload JSON NOT NULL
);
CREATE TABLE who_terms (
    entity_uri VARCHAR NOT NULL REFERENCES who_entities(uri),
    kind VARCHAR NOT NULL,
    label VARCHAR NOT NULL,
    foundation_reference VARCHAR,
    linearization_reference VARCHAR,
    deprecated BOOLEAN NOT NULL
);
CREATE TABLE who_failures (
    uri VARCHAR NOT NULL,
    attempted_at TIMESTAMPTZ NOT NULL,
    error_kind VARCHAR NOT NULL,
    http_status INTEGER
);
CREATE VIEW hierarchy AS {_HIERARCHY_QUERY};
CREATE VIEW search_content AS
    WITH positive_terms AS (
        SELECT entity_uri, string_agg(DISTINCT label, chr(10) ORDER BY label) AS terms
        FROM who_terms JOIN categories ON categories.uri = entity_uri
        WHERE kind IN ('synonym', 'indexTerm', 'inclusion') AND NOT deprecated
          AND lower(label) <> lower(categories.title)
        GROUP BY entity_uri
    )
    SELECT c.code, c.title, concat_ws(chr(10), c.title,
               CASE WHEN lower(e.fully_specified_name) <> lower(c.title) THEN e.fully_specified_name END,
               t.terms, e.definition) AS search_text
    FROM categories c
    LEFT JOIN who_entities e USING (uri)
    LEFT JOIN positive_terms t ON t.entity_uri = c.uri;
CREATE TABLE fts_snapshot (
    built_at TIMESTAMPTZ NOT NULL,
    enriched_categories BIGINT NOT NULL
);
"""


def _read_manifest(connection: DuckDBPyConnection) -> tuple[int, str] | None:
    exists = connection.execute(
        "SELECT 1 FROM information_schema.tables WHERE table_schema = 'main' AND table_name = 'kb_manifest'"
    ).fetchone()
    if not exists:
        return None
    manifest = connection.execute(
        "SELECT schema_version, release, language, api_version, taxonomy_sha256 FROM kb_manifest"
    ).fetchall()
    if len(manifest) != 1 or manifest[0][1:4] != (MMS_RELEASE, LANGUAGE, API_VERSION):
        raise ValueError("Incompatible knowledge base manifest. Build a new database.")
    return manifest[0][0], manifest[0][4]


def validate_manifest(connection: DuckDBPyConnection) -> str:
    """Return the source fingerprint after validating this artifact's schema and release."""
    manifest = _read_manifest(connection)
    if manifest is None:
        raise ValueError("Knowledge base is uninitialized. Run data-integration init.")
    version, fingerprint = manifest
    if version != SCHEMA_VERSION:
        raise ValueError("Incompatible knowledge base schema. Run data-integration init.")
    return fingerprint


def _upgrade_v1(connection: DuckDBPyConnection) -> None:
    connection.begin()
    try:
        connection.execute(f"CREATE OR REPLACE VIEW hierarchy AS {_HIERARCHY_QUERY}")
        has_cycle = connection.execute(
            """
            WITH RECURSIVE reachable(uri) AS (
                SELECT uri FROM who_entities
                WHERE len(parent_uris) = 0 OR parent_uris[1] NOT IN (SELECT uri FROM who_entities)
                UNION
                SELECT child_uri FROM hierarchy JOIN reachable ON parent_uri = uri
            )
            SELECT count(*) <> (SELECT count(*) FROM who_entities) FROM reachable
            """
        ).fetchone()[0]
        if has_cycle:
            raise ValueError("Stored hierarchy has a cycle. Build a new database.")
        connection.execute("DROP SCHEMA IF EXISTS fts_main_search_documents CASCADE")
        connection.execute("DROP TABLE IF EXISTS search_documents")
        connection.execute("DELETE FROM fts_snapshot")
        connection.execute("UPDATE kb_manifest SET schema_version = ?", [SCHEMA_VERSION])
        connection.commit()
    except BaseException:
        connection.rollback()
        raise


def initialize(connection: DuckDBPyConnection, taxonomy: Path) -> None:
    """Import the supplied taxonomy atomically or verify an existing import."""
    raw = taxonomy.read_bytes()
    fingerprint = hashlib.sha256(raw).hexdigest()
    manifest = _read_manifest(connection)
    if manifest is not None:
        version, stored_fingerprint = manifest
        if stored_fingerprint != fingerprint:
            raise ValueError("Taxonomy fingerprint changed. Build a new database.")
        if version == 1:
            _upgrade_v1(connection)
        elif version != SCHEMA_VERSION:
            raise ValueError("Incompatible knowledge base schema. Build a new database.")
        return

    supplied = json.loads(raw)
    if not isinstance(supplied, list) or not supplied:
        raise ValueError("Expected a nonempty MMS category list")
    categories = [
        {
            "code": row["code"],
            "uri": mms_uri(row["uri"], supplied=True),
            "supplied_uri": row["uri"],
            **{key: row[key] for key in ("title", "chapter", "leaf", "residual", "depth")},
        }
        for row in supplied
    ]
    connection.begin()
    try:
        connection.execute(_SCHEMA)
        connection.execute("INSERT INTO categories SELECT unnest(?, recursive := true)", [categories])
        connection.execute(
            "INSERT INTO kb_manifest VALUES (?, ?, ?, ?, ?, ?, current_timestamp)",
            [SCHEMA_VERSION, MMS_RELEASE, LANGUAGE, API_VERSION, taxonomy.name, fingerprint],
        )
        connection.commit()
    except BaseException:
        connection.rollback()
        raise


def build_fts(connection: DuckDBPyConnection, *, install: bool = False) -> None:
    """Snapshot the current corpus and rebuild its DuckDB FTS index."""
    validate_manifest(connection)
    if install:
        connection.execute("INSTALL fts")
    connection.execute("LOAD fts")
    connection.begin()
    try:
        connection.execute("CREATE OR REPLACE TABLE search_documents AS SELECT * FROM search_content")
        connection.execute(
            r"""
            PRAGMA create_fts_index('search_documents', 'code', 'search_text',
                                    stemmer = 'porter', stopwords = 'english',
                                    ignore = '[^\p{L}\p{N}]+', overwrite = 1)
            """
        )
        connection.execute("DELETE FROM fts_snapshot")
        connection.execute(
            """
            INSERT INTO fts_snapshot
            SELECT current_timestamp, count(*) FROM categories JOIN who_entities USING (uri)
            """
        )
        connection.commit()
    except BaseException:
        connection.rollback()
        raise
