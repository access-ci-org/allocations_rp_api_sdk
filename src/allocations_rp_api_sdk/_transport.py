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
from urllib.parse import quote

import httpx
import pydantic

from ._base import RPModel
from ._config import BACKOFF_BASE, BACKOFF_MAX, Settings
from ._operation import Body, ExpectedRevision, Kind, Operation
from ._revisions import revision_of
from ._sentinels import NOT_GIVEN
from .models import PageLinks, Pagination
from .errors import (
    IncompleteResponseError,
    RPAPIError,
    ResponseValidationError,
    TransportError,
    error_from_response,
)

RETRY_STATUSES = frozenset({429, 503})


def user_agent(version: str, api_version: str) -> str:
    return f"allocations-rp-api-sdk/{version} (api {api_version})"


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


def serialize_query(query: Optional[dict]) -> List[Tuple[str, str]]:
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
    return pairs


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
        "XA-API-KEY": settings.api_key,
        "User-Agent": user_agent_value,
        "Accept": "application/json",
    }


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
    path = op.path.format(**{n: quote(str(v), safe="") for n, v in zip(op.path_params, path_args)})
    headers = _headers(settings, agent)
    if op.revision is ExpectedRevision.REQUIRED and expected_revision is None:
        raise TypeError(f"{op.id} requires expected_revision")
    if expected_revision is not None:
        headers["Expected-Revision"] = revision_of(expected_revision)
    if idempotency_key is not None:
        headers["Idempotency-Key"] = idempotency_key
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
    return httpx.Request("GET", url, headers=_headers(settings, agent))


def _incomplete(op: Operation, response: httpx.Response, what: str) -> IncompleteResponseError:
    advice = "retry the request" if replay_safe(response.request) else "the request may have been applied, so check before repeating it"
    return IncompleteResponseError(f"{op.id}: {what}; {advice}")


def parse_response(
    op: Operation,
    response: httpx.Response,
    *,
    page: Optional[Callable[..., Any]] = None,
    secrets: tuple = (),
) -> Any:
    """Return the result for a response: a model, a page, or ``None`` for 204."""
    if not response.is_success:
        raise error_from_response(response, secrets)
    if response.status_code == 204 or op.kind is Kind.EMPTY:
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
            items = [op.model.model_validate(item) for item in body["data"]]
            return page(
                op,
                items,
                Pagination.model_validate(body["pagination"]),
                PageLinks.model_validate(body.get("links") or {"next": None, "previous": None}),
                response,
            )
        record = op.model.model_validate(body["data"])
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
    settings: Settings, attempt: int, request: httpx.Request, outcome: Union[httpx.Response, httpx.TransportError]
) -> Optional[float]:
    """Seconds to wait before retrying after ``outcome``, or ``None`` to give up.

    ``attempt`` counts the retries already made. Only replay-safe requests are
    retried, on a connection failure or a 429/503. A ``Retry-After`` longer than
    the backoff cap is not waited for: the caller gets the error instead.
    """
    if attempt >= settings.max_retries or not replay_safe(request):
        return None
    if isinstance(outcome, httpx.Response):
        if outcome.status_code not in RETRY_STATUSES:
            return None
        asked = retry_after_seconds(outcome)
        if asked is not None:
            return asked if asked <= BACKOFF_MAX else None
    return min(BACKOFF_MAX, BACKOFF_BASE * (2**attempt)) * (0.5 + random.random() / 2)


def _failure(request: httpx.Request, exc: Exception) -> TransportError:
    kind = IncompleteResponseError if isinstance(exc, httpx.RemoteProtocolError) else TransportError
    return kind(f"{request.method} {request.url.copy_with(query=None)}: {type(exc).__name__}: {exc}")


class SyncTransport:
    def __init__(self, settings: Settings, http: httpx.Client) -> None:
        self.settings = settings
        self.http = http
        self.sleep = time.sleep

    def send(self, request: httpx.Request) -> httpx.Response:
        attempt = 0
        while True:
            try:
                outcome: Union[httpx.Response, httpx.TransportError] = self.http.send(request, follow_redirects=False)
            except httpx.TransportError as exc:
                outcome = exc
            delay = next_delay(self.settings, attempt, request, outcome)
            if delay is None:
                if isinstance(outcome, httpx.TransportError):
                    raise _failure(request, outcome) from outcome
                return outcome
            if isinstance(outcome, httpx.Response):
                outcome.close()
            self.sleep(delay)
            attempt += 1


class AsyncTransport:
    def __init__(self, settings: Settings, http: httpx.AsyncClient) -> None:
        self.settings = settings
        self.http = http
        self.sleep = asyncio.sleep

    async def send(self, request: httpx.Request) -> httpx.Response:
        attempt = 0
        while True:
            try:
                outcome: Union[httpx.Response, httpx.TransportError] = await self.http.send(request, follow_redirects=False)
            except httpx.TransportError as exc:
                outcome = exc
            delay = next_delay(self.settings, attempt, request, outcome)
            if delay is None:
                if isinstance(outcome, httpx.TransportError):
                    raise _failure(request, outcome) from outcome
                return outcome
            if isinstance(outcome, httpx.Response):
                await outcome.aclose()
            await self.sleep(delay)
            attempt += 1
