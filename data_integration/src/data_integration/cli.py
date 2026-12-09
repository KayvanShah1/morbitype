"""Command line entry point for offline knowledge-base construction."""

import argparse
import json
from pathlib import Path

import duckdb
import httpx
from pydantic import ValidationError
from pydantic_settings import SettingsError

from data_integration.enrichment import enrich
from data_integration.reporting import coverage
from data_integration.settings import DataIntegrationSettings
from data_integration.who import WHOClient, WHOError
from morbitype.knowledge import build_fts, initialize
from morbitype.utils.logger import get_logger
from morbitype.utils.operation import OperationLogContext


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, help="DuckDB file (defaults to icd11.duckdb in the artifact directory)")
    commands = parser.add_subparsers(dest="command", required=True)
    init = commands.add_parser("init", help="Import the supplied title taxonomy")
    init.add_argument("--taxonomy", type=Path, help="MMS JSON file (defaults to the supplied taxonomy)")
    enrichment = commands.add_parser("enrich", help="Fetch missing WHO metadata and ancestors")
    enrichment.add_argument("--code", action="append", help="Restrict to this supplied code (repeatable)")
    enrichment.add_argument("--workers", type=int, choices=range(1, 17), default=4, metavar="1-16")
    index = commands.add_parser("index", help="Rebuild the FTS snapshot")
    index.add_argument("--install-fts", action="store_true", help="Install the matching extension before building")
    commands.add_parser("status", help="Report source fingerprint, coverage and failures")
    args = parser.parse_args(argv)

    if args.db is not None and args.command != "init" and not args.db.is_file():
        parser.error("Knowledge base is missing. Run data-integration init.")

    path_overrides = {"artifacts_dir": args.db.parent} if args.db is not None else {}
    try:
        settings = DataIntegrationSettings(**path_overrides)
    except ValidationError, SettingsError:
        parser.error("Invalid data integration settings.")
    except OSError as error:
        parser.error(str(error))

    database_path = args.db or settings.database_path
    if args.db is None and args.command != "init" and not database_path.is_file():
        parser.error("Knowledge base is missing. Run data-integration init.")

    logger = get_logger(__name__)
    operation = OperationLogContext(f"kb_{args.command}")
    failures = 0
    try:
        with duckdb.connect(
            str(database_path),
            read_only=args.command == "status",
            config={"autoinstall_known_extensions": False, "autoload_known_extensions": False},
        ) as connection:
            if args.command == "init":
                initialize(connection, args.taxonomy or settings.taxonomy_path)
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
