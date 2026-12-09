"""Schema and build operations for the local ICD-11 MMS knowledge base."""

import hashlib
import json
import re
from pathlib import Path

from duckdb import DuckDBPyConnection

from morbitype.sql_templates import load_queries

MMS_RELEASE = "2026-01"
LANGUAGE = "en"
API_VERSION = "v2"
MMS_ROOT = f"https://id.who.int/icd/release/11/{MMS_RELEASE}/mms"
SCHEMA_VERSION = 2
DATABASE_FILENAME = "icd11.duckdb"
_SQL = load_queries("morbitype", "knowledge.sql.jinja")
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


def _read_manifest(connection: DuckDBPyConnection) -> tuple[int, str] | None:
    exists = connection.execute(_SQL.manifest_exists).fetchone()
    if not exists:
        return None
    manifest = connection.execute(_SQL.read_manifest).fetchall()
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
        connection.execute(_SQL.replace_hierarchy)
        has_cycle = connection.execute(_SQL.hierarchy_has_cycle).fetchone()[0]
        if has_cycle:
            raise ValueError("Stored hierarchy has a cycle. Build a new database.")
        connection.execute(_SQL.discard_fts)
        connection.execute(_SQL.update_schema_version, [SCHEMA_VERSION])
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
        connection.execute(_SQL.create_schema)
        connection.execute(_SQL.insert_categories, [categories])
        connection.execute(
            _SQL.insert_manifest,
            [SCHEMA_VERSION, MMS_RELEASE, LANGUAGE, API_VERSION, taxonomy.name, fingerprint],
        )
        connection.commit()
    except BaseException:
        connection.rollback()
        raise


def load_fts(connection: DuckDBPyConnection, *, install: bool = False) -> None:
    """Load the local FTS extension, optionally installing it during a build."""
    if install:
        connection.execute(_SQL.install_fts)
    connection.execute(_SQL.load_fts)


def build_fts(connection: DuckDBPyConnection, *, install: bool = False) -> None:
    """Snapshot the current corpus and rebuild its DuckDB FTS index."""
    validate_manifest(connection)
    load_fts(connection, install=install)
    connection.begin()
    try:
        connection.execute(_SQL.rebuild_fts)
        connection.commit()
    except BaseException:
        connection.rollback()
        raise
