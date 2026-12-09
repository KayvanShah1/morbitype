import json
from threading import Event

import duckdb
import httpx
import pytest
from data_integration.cli import main
from data_integration.enrichment import enrich
from data_integration.reporting import coverage
from data_integration.settings import WHOICDAPIConfig
from data_integration.who import WHOClient, WHOError

from morbitype.knowledge import MMS_ROOT, build_fts, initialize

_CATEGORY = f"{MMS_ROOT}/11"
_RESIDUAL = f"{MMS_ROOT}/11/unspecified"
_BLOCK = f"{MMS_ROOT}/12"


@pytest.fixture
def taxonomy(tmp_path):
    path = tmp_path / "mms-2026-01.json"
    common = {"chapter": "01", "depth": 1}
    path.write_text(
        json.dumps(
            [
                {
                    **common,
                    "code": "ZZ01",
                    "title": "Sample disorder",
                    "uri": "http://id.who.int/icd/release/11/mms/11",
                    "leaf": False,
                    "residual": False,
                },
                {
                    **common,
                    "code": "ZZ01.Z",
                    "title": "Sample disorder, unspecified",
                    "uri": "http://id.who.int/icd/release/11/mms/11/unspecified",
                    "leaf": True,
                    "residual": True,
                },
            ]
        ),
        encoding="utf-8",
    )
    return path


def test_initialize_is_repeatable_and_rejects_a_new_source(taxonomy, tmp_path):
    path = str(tmp_path / "kb.duckdb")
    with duckdb.connect(path) as connection:
        initialize(connection, taxonomy)
    with duckdb.connect(path) as connection:
        initialize(connection, taxonomy)
        assert connection.execute("SELECT code, search_text FROM search_content ORDER BY code").fetchall() == [
            ("ZZ01", "Sample disorder"),
            ("ZZ01.Z", "Sample disorder, unspecified"),
        ]
        taxonomy.write_bytes(taxonomy.read_bytes() + b"\n")
        with pytest.raises(ValueError, match="fingerprint changed"):
            initialize(connection, taxonomy)


def test_explicit_db_overrides_unusable_artifacts_directory(taxonomy, tmp_path, monkeypatch, capsys):
    unusable_dir = tmp_path / "unusable"
    unusable_dir.touch()
    monkeypatch.setenv("ARTIFACTS_DIR", str(unusable_dir))
    database_path = tmp_path / "custom" / "catalog.duckdb"

    assert main(["--db", str(database_path), "init", "--taxonomy", str(taxonomy)]) == 0
    assert database_path.is_file()
    capsys.readouterr()
    assert main(["--db", str(database_path), "status"]) == 0
    assert json.loads(capsys.readouterr().out)["categories"] == 2


def test_v1_upgrade_invalidates_obsolete_fts(taxonomy):
    with duckdb.connect() as connection:
        initialize(connection, taxonomy)
        connection.execute("UPDATE kb_manifest SET schema_version = 1")
        connection.execute("CREATE TABLE search_documents AS SELECT * FROM search_content")
        connection.execute("CREATE SCHEMA fts_main_search_documents")
        connection.execute("INSERT INTO fts_snapshot VALUES (current_timestamp, 0)")

        with pytest.raises(ValueError, match="Incompatible knowledge base schema"):
            coverage(connection)
        initialize(connection, taxonomy)
        assert coverage(connection)["fts"] == "missing"
        assert connection.execute("SELECT count(*) FROM categories").fetchone() == (2,)
        assert connection.execute(
            "SELECT count(*) FROM information_schema.schemata WHERE schema_name = 'fts_main_search_documents'"
        ).fetchone() == (0,)
        assert connection.execute(
            "SELECT count(*) FROM information_schema.tables WHERE table_name = 'search_documents'"
        ).fetchone() == (0,)


def _client(http):
    return WHOClient(WHOICDAPIConfig(client_id="test-client", client_secret="test-secret"), http)


def _label(value):
    return {"@language": "en", "@value": value}


def _token(value="test-token"):
    return httpx.Response(200, json={"access_token": value, "expires_in": 3600})


def _response(uri, title, **fields):
    return httpx.Response(200, json={"@id": uri.replace("https:", "http:"), "title": _label(title), **fields})


def test_enrichment_resumes_from_database_with_ancestors_and_failure_history(taxonomy, tmp_path):
    seen = []
    residual_available = False

    def handle(request):
        if request.method == "POST":
            return _token()
        uri = str(request.url)
        seen.append(uri)
        if uri == _CATEGORY:
            return _response(
                uri,
                "WHO title variant",
                classKind="category",
                code="ZZ01",
                definition=_label("Sample definition"),
                parent=[_BLOCK],
                child=[_RESIDUAL],
                indexTerm=[{"label": _label("Search synonym")}, {"label": _label("Old wording"), "deprecated": True}],
                exclusion=[{"label": _label("Excluded sample"), "linearizationReference": _RESIDUAL}],
            )
        if uri == _RESIDUAL:
            if not residual_available:
                return httpx.Response(404)
            return _response(uri, "Residual", classKind="category", code="ZZ01.Z", parent=[_CATEGORY])
        assert uri == _BLOCK
        return _response(uri, "Uncoded group", classKind="block", code="", child=[_CATEGORY])

    path = str(tmp_path / "kb.duckdb")
    with duckdb.connect(path) as connection, httpx.Client(transport=httpx.MockTransport(handle)) as http:
        initialize(connection, taxonomy)
        assert enrich(connection, _client(http), workers=1) == 1
        assert coverage(connection)["enriched_categories"] == 1
        assert coverage(connection)["failure_history"][0]["unresolved_uris"] == 1
        assert connection.execute("SELECT code FROM who_entities WHERE uri = ?", [_BLOCK]).fetchone() == (None,)
    residual_available = True
    seen.clear()
    with duckdb.connect(path) as connection, httpx.Client(transport=httpx.MockTransport(handle)) as http:
        assert enrich(connection, _client(http), workers=1) == 0
        assert seen == [_RESIDUAL]
        status = coverage(connection)
        assert status["enriched_categories"] == 2
        assert status["unfetched_parents"] == 0
        assert status["hierarchy_links"] == 2
        assert status["failure_history"] == [
            {"kind": "entity_http", "http_status": 404, "failed_attempts": 1, "unresolved_uris": 0}
        ]
        assert connection.execute("SELECT search_text FROM search_content WHERE code='ZZ01'").fetchone() == (
            "Sample disorder\nSearch synonym\nSample definition",
        )


def test_who_client_reuses_and_refreshes_token():
    calls = []
    token_count = 0

    def handle(request):
        nonlocal token_count
        if request.method == "POST":
            token_count += 1
            assert request.headers["Authorization"].startswith("Basic ")
            assert b"scope=icdapi_access" in request.content
            return _token(f"token-{token_count}")
        calls.append(request.headers["Authorization"])
        assert request.headers["API-Version"] == "v2"
        assert request.headers["Accept-Language"] == "en"
        if token_count == 1:
            return httpx.Response(401)
        return _response(_CATEGORY, "Example")

    with httpx.Client(transport=httpx.MockTransport(handle)) as http:
        client = _client(http)
        client.get_entity(_CATEGORY)
        client.get_entity(_CATEGORY)
        with pytest.raises(ValueError, match="2026-01"):
            client.get_entity("https://example.com/11")
    assert token_count == 2
    assert calls == ["Bearer token-1", "Bearer token-2", "Bearer token-2"]


def test_long_retry_after_stops_without_retrying_immediately():
    calls = []

    def handle(request):
        if request.method == "POST":
            return _token()
        calls.append(request.url)
        return httpx.Response(429, headers={"Retry-After": "60"})

    with httpx.Client(transport=httpx.MockTransport(handle)) as http:
        client = _client(http)
        for _ in range(2):
            with pytest.raises(WHOError, match="rate_limited") as caught:
                client.get_entity(_CATEGORY)
            assert caught.value.stop
    assert len(calls) == 1


def test_response_with_wrong_code_is_recorded_without_polluting_allowlist(taxonomy):
    def handle(request):
        if request.method == "POST":
            return _token()
        return _response(str(request.url), "Wrong code", code="NOT-THE-CODE", classKind="category")

    with duckdb.connect() as connection, httpx.Client(transport=httpx.MockTransport(handle)) as http:
        initialize(connection, taxonomy)
        assert enrich(connection, _client(http), codes=["ZZ01"], workers=1) == 1
        assert connection.execute("SELECT count(*) FROM who_entities").fetchone() == (0,)
        assert connection.execute("SELECT uri, error_kind FROM who_failures").fetchone() == (_CATEGORY, "entity_schema")


def test_cyclic_who_parents_are_rejected(taxonomy):
    def handle(request):
        if request.method == "POST":
            return _token()
        uri = str(request.url)
        if uri == _CATEGORY:
            return _response(uri, "Category", code="ZZ01", classKind="category", parent=[_RESIDUAL])
        return _response(uri, "Residual", code="ZZ01.Z", classKind="category", parent=[_CATEGORY])

    with duckdb.connect() as connection, httpx.Client(transport=httpx.MockTransport(handle)) as http:
        initialize(connection, taxonomy)
        assert enrich(connection, _client(http), workers=2) == 2
        assert connection.execute("SELECT count(*) FROM hierarchy").fetchone() == (0,)
        assert connection.execute("SELECT DISTINCT error_kind FROM who_failures").fetchall() == [("hierarchy_cycle",)]


@pytest.mark.parametrize("initial_failure", [True, False])
def test_fatal_authentication_stops_and_records_failure(taxonomy, initial_failure):
    calls = []

    def handle(request):
        calls.append(request.method)
        if request.method == "GET":
            return httpx.Response(401)
        if len(calls) == 1 and not initial_failure:
            return _token()
        return httpx.Response(503)

    with duckdb.connect() as connection, httpx.Client(transport=httpx.MockTransport(handle)) as http:
        initialize(connection, taxonomy)
        with pytest.raises(WHOError, match="token_http"):
            enrich(connection, _client(http), workers=2)
        assert connection.execute("SELECT error_kind, http_status FROM who_failures").fetchall() == [
            ("token_http", 503)
        ]
        assert calls.count("POST") == (1 if initial_failure else 2)


def test_concurrent_rate_limit_records_the_originating_entity(taxonomy, monkeypatch):
    stopped = Event()

    def handle(request):
        if request.method == "POST":
            return _token()
        if str(request.url) == _CATEGORY:
            return httpx.Response(500)
        return httpx.Response(429, headers={"Retry-After": "60"})

    def wait_for_fatal_error(_delay):
        assert stopped.wait(timeout=5)

    with duckdb.connect() as connection, httpx.Client(transport=httpx.MockTransport(handle)) as http:
        initialize(connection, taxonomy)
        client = _client(http)
        original_stop = client._stop

        def stop(*args, **kwargs):
            error = original_stop(*args, **kwargs)
            stopped.set()
            return error

        monkeypatch.setattr(client, "_stop", stop)
        monkeypatch.setattr("data_integration.who.sleep", wait_for_fatal_error)
        with pytest.raises(WHOError, match="rate_limited"):
            enrich(connection, client, workers=2)
        assert connection.execute("SELECT uri, http_status FROM who_failures").fetchall() == [(_RESIDUAL, 429)]


def test_fts_preserves_numbers_in_type_labels(taxonomy):
    rows = json.loads(taxonomy.read_bytes())
    for index, row in enumerate(rows, 1):
        row["title"] = f"Type {index} sample disorder"
    taxonomy.write_text(json.dumps(rows), encoding="utf-8")
    with duckdb.connect(
        config={"autoinstall_known_extensions": False, "autoload_known_extensions": False},
    ) as connection:
        initialize(connection, taxonomy)
        try:
            connection.execute("LOAD fts")
        except duckdb.IOException:
            pytest.skip("Install the matching DuckDB FTS extension to exercise lexical indexing")
        build_fts(connection)
        for number, expected in enumerate(("ZZ01", "ZZ01.Z"), 1):
            first, second = connection.execute(
                """
                WITH scored AS MATERIALIZED (
                    SELECT code, fts_main_search_documents.match_bm25(code, ?) AS score
                    FROM search_documents
                )
                SELECT code, score FROM scored WHERE score IS NOT NULL ORDER BY score DESC, code
                """,
                [f"Type {number} sample disorder"],
            ).fetchall()
            assert first[0] == expected and first[1] > second[1]
