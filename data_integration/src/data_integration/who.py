"""Pooled client for the hosted WHO ICD API (English MMS 2026-01)."""

from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from threading import Lock
from time import monotonic, sleep
from typing import Any

import httpx

from data_integration.settings import WHOICDAPIConfig
from morbitype.knowledge import API_VERSION, LANGUAGE, mms_uri

_TOKEN_URL = "https://icdaccessmanagement.who.int/connect/token"
_ENTITY_HEADERS = {"API-Version": API_VERSION, "Accept-Language": LANGUAGE, "Accept": "application/json"}
_MAX_DELAY = 30


class WHOError(Exception):
    """Report operation and status without storing credentials or response bodies."""

    def __init__(self, kind: str, status: int | None = None, *, stop: bool = False, uri: str | None = None):
        self.kind = kind
        self.status = status
        self.stop = stop
        self.uri = uri
        super().__init__(f"WHO {kind}" + (f" (HTTP {status})" if status is not None else ""))


class WHOClient:
    def __init__(self, credentials: WHOICDAPIConfig, http: httpx.Client):
        if (
            not credentials.client_id
            or not credentials.client_secret
            or not credentials.client_secret.get_secret_value()
        ):
            raise WHOError("credentials_missing", stop=True)
        self._auth = (credentials.client_id, credentials.client_secret.get_secret_value())
        self._http = http
        self._token = ""
        self._token_expiry = 0.0
        self._token_lock = Lock()
        self._rate_lock = Lock()
        self._retry_at = 0.0
        self._stopped: tuple[str, int | None, str | None] | None = None

    def authenticate(self, *, rejected_token: str | None = None) -> str:
        with self._token_lock:
            self._check_stopped()
            if monotonic() < self._token_expiry and self._token != rejected_token:
                return self._token
            try:
                response = self._http.post(
                    _TOKEN_URL,
                    auth=self._auth,
                    data={"grant_type": "client_credentials", "scope": "icdapi_access"},
                )
            except httpx.RequestError:
                raise self._stop("token_transport") from None
            if response.status_code != 200:
                raise self._stop("token_http", response.status_code)
            try:
                data = response.json()
                token = data["access_token"]
                expires_in = int(data["expires_in"])
                if not isinstance(token, str) or not token or expires_in <= 0:
                    raise ValueError
            except ValueError, TypeError, KeyError, OverflowError:
                raise self._stop("token_payload") from None
            self._token = token
            self._token_expiry = monotonic() + max(1, expires_in - 30)
            return self._token

    def get_entity(self, uri: str) -> dict[str, Any]:
        endpoint = mms_uri(uri)
        token = self.authenticate()
        refreshed = False
        for attempt in range(3):
            try:
                response = self._get(endpoint, token)
                if response.status_code == 401 and not refreshed:
                    token = self.authenticate(rejected_token=token)
                    refreshed = True
                    response = self._get(endpoint, token)
            except httpx.RequestError:
                if attempt == 2:
                    raise WHOError("entity_transport") from None
                sleep(2**attempt)
                continue

            status = response.status_code
            if status == 200:
                try:
                    payload = response.json()
                except ValueError:
                    raise WHOError("entity_json", status) from None
                if not isinstance(payload, dict):
                    raise WHOError("entity_json", status)
                return payload

            if status == 429:
                delay = _retry_after(response.headers.get("Retry-After"), fallback=2**attempt)
                if attempt == 2 or delay > _MAX_DELAY:
                    raise self._stop("rate_limited", status, uri=endpoint)
                with self._rate_lock:
                    self._retry_at = max(self._retry_at, monotonic() + delay)
            elif status in (401, 403):
                raise self._stop("entity_http", status, uri=endpoint)
            elif attempt < 2 and (status == 408 or status >= 500):
                sleep(2**attempt)
            else:
                raise WHOError("entity_http", status)
        raise AssertionError("WHO request retry loop exhausted")

    def _get(self, endpoint: str, token: str) -> httpx.Response:
        self._wait_for_rate_limit()
        return self._http.get(endpoint, headers={**_ENTITY_HEADERS, "Authorization": f"Bearer {token}"})

    def _stop(self, kind: str, status: int | None = None, *, uri: str | None = None) -> WHOError:
        with self._rate_lock:
            if self._stopped is None:
                self._stopped = (kind, status, uri)
            first_kind, first_status, first_uri = self._stopped
            return WHOError(first_kind, first_status, stop=True, uri=first_uri)

    def _check_stopped(self) -> None:
        with self._rate_lock:
            if self._stopped is not None:
                kind, status, uri = self._stopped
                raise WHOError(kind, status, stop=True, uri=uri)

    def _wait_for_rate_limit(self) -> None:
        while True:
            self._check_stopped()
            with self._rate_lock:
                remaining = self._retry_at - monotonic()
            if remaining <= 0:
                return
            sleep(remaining)


def _retry_after(value: str | None, *, fallback: int) -> float:
    if value is None:
        return fallback
    if value.isascii() and value.isdecimal() and len(value) < 10:
        return int(value)
    try:
        retry_at = parsedate_to_datetime(value)
        return max(0, (retry_at - datetime.now(UTC)).total_seconds())
    except ValueError, TypeError, OverflowError:
        return fallback
