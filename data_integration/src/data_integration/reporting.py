"""Coverage and provenance reporting for a built knowledge base."""

from duckdb import DuckDBPyConnection

from morbitype.knowledge import MMS_RELEASE, validate_manifest
from morbitype.sql_templates import load_queries

_SQL = load_queries("data_integration", "reporting.sql.jinja")


def coverage(connection: DuckDBPyConnection) -> dict:
    fingerprint = validate_manifest(connection)
    categories, enriched, defined, long_defined, named, noted = connection.execute(_SQL.category_coverage).fetchone()
    hierarchy_links = connection.execute(_SQL.hierarchy_count).fetchone()[0]
    missing_parents = connection.execute(_SQL.missing_parents).fetchone()[0]
    terms = connection.execute(_SQL.term_coverage).fetchall()
    failures = connection.execute(_SQL.failure_history).fetchall()
    snapshot = connection.execute(_SQL.fts_coverage).fetchone()
    return {
        "release": MMS_RELEASE,
        "taxonomy_sha256": fingerprint,
        "categories": categories,
        "enriched_categories": enriched,
        "categories_with_definition": defined,
        "categories_with_long_definition": long_defined,
        "categories_with_fully_specified_name": named,
        "categories_with_coding_note": noted,
        "categories_with_terms": dict(terms),
        "hierarchy_links": hierarchy_links,
        "unfetched_parents": missing_parents,
        "failure_history": [
            {"kind": kind, "http_status": status, "failed_attempts": count, "unresolved_uris": unresolved}
            for kind, status, count, unresolved in failures
        ],
        "fts": "missing" if snapshot is None else ("current" if snapshot[0] == enriched else "stale"),
    }
