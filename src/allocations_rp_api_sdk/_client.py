"""The synchronous and asynchronous clients."""

from __future__ import annotations

import functools
from typing import Any, AsyncIterator, Dict, Iterator, Optional, Tuple

import httpx

from . import _operations as ops
from . import models as m
from ._base import RPModel
from ._config import Settings, resolve_settings
from ._operation import AckOperation, Body, Operation, QueueOperation
from ._paging import AsyncPage, DrainCursor, Page, effective_limit
from ._sentinels import DEFAULT_LIMIT
from ._transport import (
    AsyncTransport,
    SyncTransport,
    build_link_request,
    build_request,
    parse_response,
    user_agent,
)
from ._version import API_VERSION, __version__
from .resources._async import Namespaces as AsyncNamespaces
from .resources._sync import Namespaces as SyncNamespaces


class _Core:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._agent = user_agent(__version__, API_VERSION)
        self._maxima: Optional[Dict[str, Optional[int]]] = None

    def _secrets(self) -> Tuple[str, ...]:
        return (self.settings.api_key,)

    def _remember(self, site: m.SiteResponse) -> m.SiteResponse:
        self._maxima = {path: policy.maximum for path, policy in site.pagination.items()}
        return site

    def _needs_limits(self, query: Optional[dict]) -> bool:
        return self._maxima is None and (query or {}).get("limit") is DEFAULT_LIMIT

    def _build(
        self,
        op: Operation,
        path_args: tuple,
        query: Optional[dict],
        body: Optional[dict],
        expected_revision: Any,
        idempotency_key: Optional[str],
    ) -> httpx.Request:
        query = dict(query or {})
        if "limit" in query:
            query["limit"] = effective_limit(op, query["limit"], query, self._maxima or {})
        return build_request(
            self.settings, self._agent, op, path_args, query, body, expected_revision, idempotency_key
        )

    def _ack_arguments(
        self, op: AckOperation, notification_or_id: Any, notification_version: Optional[int]
    ) -> Tuple[tuple, Optional[dict]]:
        if isinstance(notification_or_id, RPModel):
            if not isinstance(notification_or_id, op.ack_item):
                raise TypeError(
                    f"{op.id} takes a {op.ack_item.__name__} or an id, not {type(notification_or_id).__name__}"
                )
            identifier = getattr(notification_or_id, op.ack_field)
            if op.body is not Body.NONE and notification_version is None:
                notification_version = getattr(notification_or_id, "notification_version")
        else:
            identifier = notification_or_id
        if op.body is Body.NONE:
            return (identifier,), None
        if notification_version is None:
            raise TypeError(f"{op.id} needs notification_version when given an id")
        return (identifier,), {"notification_version": notification_version}


class Client(_Core, SyncNamespaces):
    """Synchronous client.

    Settings come from the arguments, then ``RP_API_URL``, ``RP_API_SITE`` and
    ``RP_API_KEY``. Pass ``http_client`` to supply your own ``httpx.Client``;
    its own timeout then applies and ``timeout`` is ignored, and the SDK does
    not close it.
    """

    def __init__(
        self,
        base_url: Optional[str] = None,
        site: Optional[str] = None,
        api_key: Optional[str] = None,
        *,
        timeout: float = 30.0,
        max_retries: int = 2,
        http_client: Optional[httpx.Client] = None,
    ) -> None:
        super().__init__(resolve_settings(base_url, site, api_key, timeout=timeout, max_retries=max_retries))
        self._owns_http = http_client is None
        self._http = http_client or httpx.Client(timeout=self.settings.timeout)
        self._transport = SyncTransport(self.settings, self._http)
        self._page = functools.partial(Page, fetch=self._fetch_page)
        self._build_namespaces()

    def __enter__(self) -> "Client":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    def close(self) -> None:
        """Close the underlying HTTP client if this client created it."""
        if self._owns_http:
            self._http.close()

    def __repr__(self) -> str:
        return f"Client({self.settings!r})"

    def me(self) -> m.SiteResponse:
        """Site identity, capabilities and collection limits.

        Also refreshes the page-size maxima that cap default limits. Without a
        call here, the first collection call that uses the default limit reads
        ``/me`` once.
        """
        return self._remember(self._call(ops.get_me, ()))

    def _execute(self, op: Operation, request: httpx.Request) -> Any:
        return parse_response(op, self._transport.send(request), page=self._page, secrets=self._secrets())

    def _call(
        self,
        op: Operation,
        path_args: tuple,
        *,
        query: Optional[dict] = None,
        body: Optional[dict] = None,
        expected_revision: Any = None,
        idempotency_key: Optional[str] = None,
    ) -> Any:
        if self._needs_limits(query):
            self.me()
        return self._execute(op, self._build(op, path_args, query, body, expected_revision, idempotency_key))

    def _fetch_page(self, op: Operation, link: str) -> Page:
        return self._execute(op, build_link_request(self.settings, self._agent, link))

    def _iter(self, op: Operation, path_args: tuple, *, query: Optional[dict] = None) -> Iterator[Any]:
        page: Optional[Page] = self._call(op, path_args, query=query)
        while page is not None:
            yield from page
            page = page.next_page()

    def _drain(self, op: QueueOperation, path_args: tuple, *, query: Optional[dict] = None) -> Iterator[Any]:
        cursor = DrainCursor(op.drain_key, int((query or {}).get("offset") or 0))
        while True:
            page = self._call(op, path_args, query={**(query or {}), "offset": cursor.offset})
            fresh = cursor.advance(page)
            if fresh is None:
                return
            yield from fresh

    def _acknowledge(
        self, op: AckOperation, notification_or_id: Any, *, notification_version: Optional[int] = None
    ) -> Any:
        path_args, body = self._ack_arguments(op, notification_or_id, notification_version)
        return self._call(op, path_args, body=body)


class AsyncClient(_Core, AsyncNamespaces):
    """Asynchronous client; the same surface as :class:`Client` with awaitable calls."""

    def __init__(
        self,
        base_url: Optional[str] = None,
        site: Optional[str] = None,
        api_key: Optional[str] = None,
        *,
        timeout: float = 30.0,
        max_retries: int = 2,
        http_client: Optional[httpx.AsyncClient] = None,
    ) -> None:
        super().__init__(resolve_settings(base_url, site, api_key, timeout=timeout, max_retries=max_retries))
        self._owns_http = http_client is None
        self._http = http_client or httpx.AsyncClient(timeout=self.settings.timeout)
        self._transport = AsyncTransport(self.settings, self._http)
        self._page = functools.partial(AsyncPage, fetch=self._fetch_page)
        self._build_namespaces()

    async def __aenter__(self) -> "AsyncClient":
        return self

    async def __aexit__(self, *exc: Any) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        """Close the underlying HTTP client if this client created it."""
        if self._owns_http:
            await self._http.aclose()

    def __repr__(self) -> str:
        return f"AsyncClient({self.settings!r})"

    async def me(self) -> m.SiteResponse:
        """Site identity, capabilities and collection limits.

        Also refreshes the page-size maxima that cap default limits. Without a
        call here, the first collection call that uses the default limit reads
        ``/me`` once.
        """
        return self._remember(await self._call(ops.get_me, ()))

    async def _execute(self, op: Operation, request: httpx.Request) -> Any:
        return parse_response(op, await self._transport.send(request), page=self._page, secrets=self._secrets())

    async def _call(
        self,
        op: Operation,
        path_args: tuple,
        *,
        query: Optional[dict] = None,
        body: Optional[dict] = None,
        expected_revision: Any = None,
        idempotency_key: Optional[str] = None,
    ) -> Any:
        if self._needs_limits(query):
            await self.me()
        return await self._execute(op, self._build(op, path_args, query, body, expected_revision, idempotency_key))

    async def _fetch_page(self, op: Operation, link: str) -> AsyncPage:
        return await self._execute(op, build_link_request(self.settings, self._agent, link))

    async def _iter(self, op: Operation, path_args: tuple, *, query: Optional[dict] = None) -> AsyncIterator[Any]:
        page: Optional[AsyncPage] = await self._call(op, path_args, query=query)
        while page is not None:
            for item in page:
                yield item
            page = await page.next_page()

    async def _drain(self, op: QueueOperation, path_args: tuple, *, query: Optional[dict] = None) -> AsyncIterator[Any]:
        cursor = DrainCursor(op.drain_key, int((query or {}).get("offset") or 0))
        while True:
            page = await self._call(op, path_args, query={**(query or {}), "offset": cursor.offset})
            fresh = cursor.advance(page)
            if fresh is None:
                return
            for item in fresh:
                yield item

    async def _acknowledge(
        self, op: AckOperation, notification_or_id: Any, *, notification_version: Optional[int] = None
    ) -> Any:
        path_args, body = self._ack_arguments(op, notification_or_id, notification_version)
        return await self._call(op, path_args, body=body)
