"""Coverage and provenance reporting for a built knowledge base."""

from duckdb import DuckDBPyConnection

from morbitype.knowledge import MMS_RELEASE, validate_manifest


def coverage(connection: DuckDBPyConnection) -> dict:
    fingerprint = validate_manifest(connection)
    categories, enriched, defined, long_defined, named, noted = connection.execute(
        """
        SELECT count(*), count(e.uri), count(definition), count(long_definition),
               count(fully_specified_name), count(coding_note)
        FROM categories LEFT JOIN who_entities e USING (uri)
        """
    ).fetchone()
    hierarchy_links = connection.execute("SELECT count(*) FROM hierarchy").fetchone()[0]
    missing_parents = connection.execute(
        """
        SELECT count(DISTINCT parent_uri)
        FROM hierarchy
        WHERE parent_uri NOT IN (SELECT uri FROM who_entities)
          AND child_uri IN (SELECT uri FROM who_entities)
        """
    ).fetchone()[0]
    terms = connection.execute(
        """
        SELECT kind, count(DISTINCT entity_uri)
        FROM who_terms JOIN categories ON uri = entity_uri
        GROUP BY kind ORDER BY kind
        """
    ).fetchall()
    failures = connection.execute(
        """
        SELECT error_kind, http_status, count(*),
               count(DISTINCT who_failures.uri) FILTER (WHERE e.uri IS NULL)
        FROM who_failures LEFT JOIN who_entities e USING (uri)
        GROUP BY error_kind, http_status ORDER BY error_kind, http_status
        """
    ).fetchall()
    snapshot = connection.execute("SELECT enriched_categories FROM fts_snapshot").fetchone()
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
