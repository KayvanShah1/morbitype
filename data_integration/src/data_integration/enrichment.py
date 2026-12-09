"""Normalize WHO JSON-LD and persist resumable batches on one DuckDB writer."""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from itertools import batched
from typing import Any

from duckdb import DuckDBPyConnection

from data_integration.who import WHOClient, WHOError
from morbitype.knowledge import LANGUAGE, MMS_RELEASE, MMS_ROOT, mms_uri, validate_manifest
from morbitype.utils.logger import get_logger

_TERM_KINDS = ("synonym", "indexTerm", "inclusion", "exclusion", "foundationChildElsewhere")
_BATCH_SIZE = 64


def _text(term: Any) -> str | None:
    if term is None:
        return None
    if not isinstance(term, dict):
        raise TypeError("Expected a localized term")
    if term.get("@language", LANGUAGE) != LANGUAGE:
        raise ValueError("Unexpected WHO language")
    return term["@value"].strip() or None


def normalize_entity(
    uri: str, expected_code: str | None, payload: dict[str, Any]
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    code = payload.get("code") or None
    kind = "release" if uri == MMS_ROOT else payload["classKind"]
    if mms_uri(payload["@id"]) != uri or (expected_code and (code != expected_code or kind != "category")):
        raise ValueError("WHO entity identity does not match request")
    if uri == MMS_ROOT and payload.get("releaseId") != MMS_RELEASE:
        raise ValueError("WHO release root does not match request")
    title = _text(payload["title"])
    if title is None or not isinstance(kind, str) or not kind:
        raise ValueError("Missing WHO entity title or class kind")
    parents = sorted({mms_uri(value) for value in payload.get("parent", [])})
    children = sorted({mms_uri(value) for value in payload.get("child", [])})
    if uri in parents or uri in children or len(parents) > 1:
        raise ValueError("Invalid MMS hierarchy links")
    entity = {
        "uri": uri,
        "code": code,
        "class_kind": kind,
        "title": title,
        "definition": _text(payload.get("definition")),
        "long_definition": _text(payload.get("longDefinition")),
        "fully_specified_name": _text(payload.get("fullySpecifiedName")),
        "coding_note": _text(payload.get("codingNote")),
        "foundation_uri": payload.get("source") or payload.get("foundationReference"),
        "parent_uris": parents,
        "child_uris": children,
        "fetched_at": datetime.now(UTC),
        "payload": json.dumps(payload, ensure_ascii=False),
    }
    terms = []
    for term_kind in _TERM_KINDS:
        for term in payload.get(term_kind, []):
            label = _text(term.get("label"))
            if label is not None:
                terms.append(
                    {
                        "entity_uri": uri,
                        "kind": term_kind,
                        "label": label,
                        "foundation_reference": term.get("foundationReference"),
                        "linearization_reference": term.get("linearizationReference"),
                        "deprecated": term.get("deprecated") is True,
                    }
                )
    return entity, terms


def _cyclic_entities(entities: list[dict[str, Any]], stored_parents: dict[str, list[str]]) -> set[str]:
    new_parents = {entity["uri"]: entity["parent_uris"] for entity in entities}
    invalid = set()
    for uri in new_parents:
        path = {uri}
        current = uri
        while parents := new_parents.get(current, stored_parents.get(current, [])):
            current = parents[0]
            if current in path:
                invalid.add(uri)
                break
            path.add(current)
    return invalid


def _failure(uri: str, error: WHOError) -> dict[str, Any]:
    return {
        "uri": error.uri or uri,
        "attempted_at": datetime.now(UTC),
        "error_kind": error.kind,
        "http_status": error.status,
    }


def enrich(
    connection: DuckDBPyConnection, client: WHOClient, *, codes: list[str] | None = None, workers: int = 4
) -> int:
    """Fill missing WHO metadata and ancestors. Return the number of failed targets."""
    validate_manifest(connection)
    logger = get_logger(__name__)
    known_codes = dict(connection.execute("SELECT uri, code FROM categories").fetchall())
    requested = set(codes or known_codes.values())
    unknown = requested.difference(known_codes.values())
    if unknown:
        raise ValueError(f"Codes outside supplied taxonomy: {', '.join(sorted(unknown))}")

    parents_by_uri = dict(connection.execute("SELECT uri, parent_uris FROM who_entities").fetchall())
    pending = {uri for uri, code in known_codes.items() if code in requested}
    visited = set()
    failures = fetched = 0

    def fetch(uri: str):
        try:
            payload = client.get_entity(uri)
            return normalize_entity(uri, known_codes.get(uri), payload)
        except WHOError as error:
            return error
        except ValueError, KeyError, TypeError, AttributeError:
            return WHOError("entity_schema", 200)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        while pending:
            visited.update(pending)
            missing = sorted(pending.difference(parents_by_uri))
            if missing:
                try:
                    client.authenticate()
                except WHOError as error:
                    connection.execute(
                        "INSERT INTO who_failures SELECT unnest(?, recursive := true)", [[_failure(missing[0], error)]]
                    )
                    raise
            for batch in batched(missing, _BATCH_SIZE):
                entities, terms, errors = [], [], []
                stop = None
                for uri, result in zip(batch, pool.map(fetch, batch, buffersize=workers), strict=True):
                    if isinstance(result, WHOError):
                        errors.append(_failure(uri, result))
                        if result.stop:
                            stop = result
                            break
                    else:
                        entity, entity_terms = result
                        entities.append(entity)
                        terms.extend(entity_terms)

                if invalid := _cyclic_entities(entities, parents_by_uri):
                    entities = [row for row in entities if row["uri"] not in invalid]
                    terms = [row for row in terms if row["entity_uri"] not in invalid]
                    errors.extend(_failure(uri, WHOError("hierarchy_cycle", 200)) for uri in sorted(invalid))

                connection.begin()
                try:
                    for table, records in (
                        ("who_entities", entities),
                        ("who_terms", terms),
                        ("who_failures", errors),
                    ):
                        if records:
                            connection.execute(f"INSERT INTO {table} SELECT unnest(?, recursive := true)", [records])
                    connection.commit()
                except BaseException:
                    connection.rollback()
                    raise
                parents_by_uri.update((row["uri"], row["parent_uris"]) for row in entities)
                fetched += len(entities)
                failures += len(errors)
                if fetched + failures <= _BATCH_SIZE or (fetched + failures) % (_BATCH_SIZE * 10) < _BATCH_SIZE:
                    logger.info("WHO enrichment progress", extra={"fetched": fetched, "failed": failures})
                if stop:
                    raise stop
            pending = {parent for uri in pending for parent in parents_by_uri.get(uri, [])} - visited
    return failures
