"""Command line entry point for offline knowledge-base construction."""

import argparse
import json
from pathlib import Path

import duckdb
import httpx

from data_integration.enrichment import enrich
from data_integration.who import WHOClient, WHOError
from morbitype.knowledge import MMS_RELEASE, build_fts, initialize, validate_manifest
from morbitype.settings import settings
from morbitype.utils.logger import get_logger
from morbitype.utils.operation import OperationLogContext


def coverage(connection: duckdb.DuckDBPyConnection) -> dict:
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=settings.project_root / "artifacts" / "icd11.duckdb")
    commands = parser.add_subparsers(dest="command", required=True)
    init = commands.add_parser("init", help="Import the supplied title taxonomy")
    init.add_argument("--taxonomy", type=Path, default=settings.data_dir / f"mms-{MMS_RELEASE}.json")
    enrichment = commands.add_parser("enrich", help="Fetch missing WHO metadata and ancestors")
    enrichment.add_argument("--code", action="append", help="Restrict to this supplied code (repeatable)")
    enrichment.add_argument("--workers", type=int, choices=range(1, 17), default=4, metavar="1-16")
    index = commands.add_parser("index", help="Rebuild the FTS snapshot")
    index.add_argument("--install-fts", action="store_true", help="Install the matching extension before building")
    commands.add_parser("status", help="Report source fingerprint, coverage and failures")
    args = parser.parse_args(argv)

    if args.command == "init":
        args.db.parent.mkdir(parents=True, exist_ok=True)
    elif not args.db.is_file():
        parser.error("Knowledge base is missing. Run data-integration init.")

    logger = get_logger(__name__)
    operation = OperationLogContext(f"kb_{args.command}")
    failures = 0
    try:
        with duckdb.connect(
            str(args.db),
            read_only=args.command == "status",
            config={"autoinstall_known_extensions": False, "autoload_known_extensions": False},
        ) as connection:
            if args.command == "init":
                initialize(connection, args.taxonomy)
            elif args.command == "enrich":
                with httpx.Client(timeout=15, limits=httpx.Limits(max_connections=args.workers)) as http:
                    client = WHOClient(settings.who_icd_api, http)
                    failures = enrich(connection, client, codes=args.code, workers=args.workers)
            elif args.command == "index":
                build_fts(connection, install=args.install_fts)
            result = coverage(connection)
    except (OSError, KeyError, TypeError, ValueError, duckdb.Error, WHOError) as error:
        logger.error("%s", error, extra=operation.completed_extra())
        return 1
    logger.info("Knowledge base operation complete", extra=operation.completed_extra())
    print(json.dumps(result, indent=2))
    return int(failures > 0)


if __name__ == "__main__":
    raise SystemExit(main())
