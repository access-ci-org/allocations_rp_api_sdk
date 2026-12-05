"""Request building, response parsing and retries.

Everything here is a pure function except the two ``send`` loops, which differ
only in how they send and sleep; ``next_delay`` makes every retry decision.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import random
import time
from email.utils import parsedate_to_datetime
from typing import Any, Callable, List, Optional, Tuple, Union
from urllib.parse import quote, urlsplit

import httpx
import pydantic

from ._base import RPModel
from ._config import BACKOFF_BASE, BACKOFF_MAX, Settings
from ._operation import Body, ExpectedRevision, Kind, Operation
from ._revisions import revision_of
from ._sentinels import NOT_GIVEN
from ._version import DISTRIBUTION
from .models import PageLinks, Pagination
from .errors import (
    IncompleteResponseError,
    RPAPIError,
    ResponseValidationError,
    TransportError,
    error_from_response,
)

RETRY_STATUSES = frozenset({429, 503})
# Raised before anything reaches the network: repeating the request cannot help.
NOT_RETRYABLE = (httpx.LocalProtocolError, httpx.UnsupportedProtocol)
API_KEY_HEADER = "XA-API-KEY"
REDACTED = "***"
IDEMPOTENCY_KEY_MAX = 200


def user_agent(version: str, api_version: str) -> str:
    return f"{DISTRIBUTION}/{version} (api {api_version})"


def _jsonable(value: Any) -> Any:
    if isinstance(value, pydantic.BaseModel):
        return value.model_dump(mode="json", exclude_unset=True)
    if isinstance(value, dict):
        return {k: _jsonable(v) for k, v in value.items() if v is not NOT_GIVEN}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if isinstance(value, (dt.datetime, dt.date)):
        return value.isoformat()
    return value


def serialize_query(query: Optional[dict]) -> Tuple[Tuple[str, str], ...]:
    """Turn keyword arguments into query pairs: ``None`` is omitted, booleans are lowercase."""
    pairs: List[Tuple[str, str]] = []
    for name, value in (query or {}).items():
        if value is None or value is NOT_GIVEN:
            continue
        values = value if isinstance(value, (list, tuple)) else [value]
        for item in values:
            if isinstance(item, bool):
                pairs.append((name, "true" if item else "false"))
            elif isinstance(item, (dt.datetime, dt.date)):
                pairs.append((name, item.isoformat()))
            else:
                pairs.append((name, str(item)))
    return tuple(pairs)


def build_body(op: Operation, body: Optional[dict]) -> Optional[dict]:
    if op.body is Body.NONE:
        return None
    fields = {k: v for k, v in (body or {}).items() if v is not NOT_GIVEN}
    if not fields and op.body is Body.OPTIONAL:
        return None
    return _jsonable(fields)


def _headers(settings: Settings, user_agent_value: str) -> dict:
    return {
        "XA-SITE": settings.site,
        API_KEY_HEADER: settings.api_key,
        "User-Agent": user_agent_value,
        "Accept": "application/json",
    }


def _path_segment(op: Operation, name: str, value: Any) -> str:
    text = str(value)
    if text in ("", ".", ".."):
        raise ValueError(f"{op.id}: {name} must not be {text!r}")
    return quote(text, safe="")


def check_idempotency_key(key: str) -> str:
    """Refuse a key that cannot be sent: 1 to 200 printable ASCII characters, spaces only inside."""
    if not isinstance(key, str):
        raise TypeError(f"idempotency_key must be a string, not {type(key).__name__}")
    if not key or key != key.strip() or len(key) > IDEMPOTENCY_KEY_MAX or not all(" " <= c <= "~" for c in key):
        raise ValueError(
            f"idempotency_key must be 1 to {IDEMPOTENCY_KEY_MAX} printable ASCII characters "
            "with no leading or trailing spaces; "
            "use new_idempotency_key()"
        )
    return key


def build_request(
    settings: Settings,
    agent: str,
    op: Operation,
    path_args: tuple,
    query: Optional[dict] = None,
    body: Optional[dict] = None,
    expected_revision: Any = None,
    idempotency_key: Optional[str] = None,
) -> httpx.Request:
    if len(path_args) != len(op.path_params):
        raise TypeError(f"{op.id} takes {len(op.path_params)} path arguments, got {len(path_args)}")
    path = op.path.format(**{n: _path_segment(op, n, v) for n, v in zip(op.path_params, path_args)})
    headers = _headers(settings, agent)
    if op.revision is ExpectedRevision.REQUIRED and expected_revision is None:
        raise TypeError(f"{op.id} requires expected_revision")
    if expected_revision is not None:
        headers["Expected-Revision"] = revision_of(expected_revision)
    if idempotency_key is not None:
        headers["Idempotency-Key"] = check_idempotency_key(idempotency_key)
    payload = build_body(op, body)
    return httpx.Request(
        op.method,
        settings.base_url + path,
        params=serialize_query(query),
        headers=headers,
        json=payload,
    )


def build_link_request(settings: Settings, agent: str, link: str) -> httpx.Request:
    """Request a ``links.next`` URL. Only paths on the configured service are followed."""
    if link.startswith("/"):
        url = settings.base_url + link
    elif link.startswith(settings.base_url + "/"):
        url = link
    else:
        raise RPAPIError("refusing to follow a link outside the configured service")
    if any(segment in (".", "..") for segment in urlsplit(url).path.split("/")):
        raise RPAPIError("refusing to follow a link with . or .. path segments")
    return httpx.Request("GET", url, headers=_headers(settings, agent))


def _advice(request: httpx.Request) -> str:
    if replay_safe(request):
        return "retry the request"
    return "the request may have been applied, so check before repeating it"


def _incomplete(op: Operation, response: httpx.Response, what: str) -> IncompleteResponseError:
    return IncompleteResponseError(f"{op.id}: {what}; {_advice(response.request)}")


def parse_response(
    op: Operation,
    response: httpx.Response,
    *,
    page: Callable[..., Any],
    secrets: tuple = (),
) -> Any:
    """Return the result for a response: a model, a page, or ``None`` for 204."""
    if not response.is_success:
        raise error_from_response(response, secrets)
    model = op.model
    if response.status_code == 204 or model is None:
        return None
    try:
        body = response.json()
    except ValueError as exc:
        raise _incomplete(op, response, "the response body is not complete JSON") from exc
    if not isinstance(body, dict) or "data" not in body:
        raise _incomplete(op, response, "the response has no data envelope")
    try:
        if op.kind is Kind.COLLECTION:
            if not isinstance(body["data"], list) or not isinstance(body.get("pagination"), dict):
                raise _incomplete(op, response, "the collection response has no pagination")
            items = [model.model_validate(item) for item in body["data"]]
            return page(
                op,
                items,
                Pagination.model_validate(body["pagination"]),
                PageLinks.model_validate(body.get("links") or {"next": None, "previous": None}),
                response,
            )
        record = model.model_validate(body["data"])
    except pydantic.ValidationError as exc:
        raise ResponseValidationError(f"{op.id}: the response did not match its model: {exc}") from exc
    if isinstance(record, RPModel):
        record._response = response
        meta = body.get("meta")
        if isinstance(meta, dict) and isinstance(meta.get("write_revision"), str):
            record._meta_revision = meta["write_revision"]
    return record


def replay_safe(request: httpx.Request) -> bool:
    return request.method == "GET" or "Idempotency-Key" in request.headers


def refused_untouched(outcome: Union[httpx.Response, httpx.RequestError]) -> bool:
    """Whether the service turned the request away before reading or changing anything.

    True for a 429 (too many requests) and for a 503 whose code is
    ``write_busy`` (the write waited too long for another update). Either may
    be sent again whatever the method, with or without an idempotency key.
    """
    if not isinstance(outcome, httpx.Response):
        return False
    if outcome.status_code == 429:
        return True
    if outcome.status_code != 503:
        return False
    try:
        body = outcome.json()
    except (ValueError, httpx.ResponseNotRead):
        return False
    return isinstance(body, dict) and body.get("code") == "write_busy"


def retry_after_seconds(response: httpx.Response) -> Optional[float]:
    value = response.headers.get("retry-after")
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        pass
    try:
        when = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=dt.timezone.utc)
    return max(0.0, (when - dt.datetime.now(dt.timezone.utc)).total_seconds())


def next_delay(
    settings: Settings, attempt: int, request: httpx.Request, outcome: Union[httpx.Response, httpx.RequestError]
) -> Optional[float]:
    """Seconds to wait before retrying after ``outcome``, or ``None`` to give up.

    ``attempt`` counts the retries already made. Replay-safe requests are
    retried on a connection failure or a 429/503; any request is retried when
    the service refused it untouched. A ``Retry-After`` longer than the backoff
    cap is not waited for: the caller gets the error instead.
    """
    if attempt >= settings.max_retries or not (replay_safe(request) or refused_untouched(outcome)):
        return None
    if isinstance(outcome, httpx.Response):
        if outcome.status_code not in RETRY_STATUSES:
            return None
        asked = retry_after_seconds(outcome)
        if asked is not None:
            return asked if asked <= BACKOFF_MAX else None
    elif not isinstance(outcome, httpx.TransportError) or isinstance(outcome, NOT_RETRYABLE):
        return None
    return min(BACKOFF_MAX, BACKOFF_BASE * (2**attempt)) * (0.5 + random.random() / 2)


def _failure(request: httpx.Request, exc: Exception) -> TransportError:
    where = f"{request.method} {request.url.copy_with(query=None)}"
    if isinstance(exc, NOT_RETRYABLE):
        return TransportError(f"{where}: {type(exc).__name__}: the request could not be sent; check the client settings")
    kind = IncompleteResponseError if isinstance(exc, httpx.RemoteProtocolError) else TransportError
    return kind(f"{where}: {type(exc).__name__}: {exc}; {_advice(request)}")


def redact_key(request: httpx.Request) -> None:
    """Mask the API key on a sent request, so responses and errors that keep it never show the key."""
    if API_KEY_HEADER in request.headers:
        request.headers[API_KEY_HEADER] = REDACTED


class SyncTransport:
    def __init__(self, settings: Settings, http: httpx.Client) -> None:
        self.settings = settings
        self.http = http
        self.sleep = time.sleep

    def send(self, request: httpx.Request) -> httpx.Response:
        attempt = 0
        try:
            while True:
                try:
                    outcome: Union[httpx.Response, httpx.RequestError] = self.http.send(request, follow_redirects=False)
                except httpx.RequestError as exc:
                    outcome = exc
                delay = next_delay(self.settings, attempt, request, outcome)
                if delay is None:
                    if isinstance(outcome, httpx.RequestError):
                        raise _failure(request, outcome) from outcome
                    return outcome
                if isinstance(outcome, httpx.Response):
                    outcome.close()
                self.sleep(delay)
                attempt += 1
        finally:
            redact_key(request)


class AsyncTransport:
    def __init__(self, settings: Settings, http: httpx.AsyncClient) -> None:
        self.settings = settings
        self.http = http
        self.sleep = asyncio.sleep

    async def send(self, request: httpx.Request) -> httpx.Response:
        attempt = 0
        try:
            while True:
                try:
                    outcome: Union[httpx.Response, httpx.RequestError] = await self.http.send(request, follow_redirects=False)
                except httpx.RequestError as exc:
                    outcome = exc
                delay = next_delay(self.settings, attempt, request, outcome)
                if delay is None:
                    if isinstance(outcome, httpx.RequestError):
                        raise _failure(request, outcome) from outcome
                    return outcome
                if isinstance(outcome, httpx.Response):
                    await outcome.aclose()
                await self.sleep(delay)
                attempt += 1
        finally:
            redact_key(request)
