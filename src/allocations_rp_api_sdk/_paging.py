"""Pages, the default page size, and the queue-draining cursor."""

from __future__ import annotations

from typing import Any, Awaitable, Callable, Dict, Generic, Iterator, List, Optional, Tuple, TypeVar

import httpx

from ._operation import Operation
from ._sentinels import DEFAULT_LIMIT
from .models import PageLinks, Pagination

T = TypeVar("T")

DEFAULT_PAGE_SIZE = 1000
HISTORY_PAGE_SIZE = 500


def effective_limit(op: Operation, limit: Any, query: dict, maxima: Dict[str, Optional[int]]) -> Optional[int]:
    """Resolve a ``limit`` argument.

    The default is the server's streaming threshold (1000 rows, 500 when a
    history include is requested), lowered to the operation's maximum from the
    site's ``/me``. An explicit integer is sent as is (the server's 422 is the
    truth) and ``None`` asks for the complete, streamed collection.
    """
    if limit is not DEFAULT_LIMIT:
        return limit
    size = HISTORY_PAGE_SIZE if any(query.get(name) for name in op.history_params) else DEFAULT_PAGE_SIZE
    ceiling = maxima.get(op.path)
    return min(size, ceiling) if ceiling else size


class _PageBase(Generic[T]):
    def __init__(
        self,
        op: Operation,
        data: List[T],
        pagination: Pagination,
        links: PageLinks,
        response: httpx.Response,
        fetch: Callable[[Operation, str], Any],
    ) -> None:
        self._op = op
        self._fetch = fetch
        self.data = data
        self.pagination = pagination
        self.links = links
        self.response = response

    @property
    def has_more(self) -> bool:
        return self.pagination.has_more

    def __iter__(self) -> Iterator[T]:
        return iter(self.data)

    def __len__(self) -> int:
        return len(self.data)

    def __repr__(self) -> str:
        return f"{type(self).__name__}({self._op.id}, returned={len(self.data)}, has_more={self.has_more})"


class Page(_PageBase[T]):
    """One page of a collection: ``data``, ``pagination``, ``links`` and the raw ``response``."""

    def next_page(self) -> "Optional[Page[T]]":
        """Fetch the page ``links.next`` points at, or ``None`` on the last page."""
        if not self.links.next:
            return None
        return self._fetch(self._op, self.links.next)


class AsyncPage(_PageBase[T]):
    """One page of a collection: ``data``, ``pagination``, ``links`` and the raw ``response``."""

    async def next_page(self) -> "Optional[AsyncPage[T]]":
        """Fetch the page ``links.next`` points at, or ``None`` on the last page."""
        if not self.links.next:
            return None
        return await self._fetch(self._op, self.links.next)


def item_key(item: Any, fields: Tuple[str, ...]) -> tuple:
    return tuple(getattr(item, name) for name in fields)


class DrainCursor:
    """Decides what to request and yield next when draining a queue.

    Each entity is yielded at most once. Items the caller saw but did not
    remove stay at the front of the queue, so the next offset skips exactly
    those; a page with nothing new ends the drain unless more rows follow it,
    in which case the cursor moves past the page. It can never repeat a request
    without making progress.
    """

    def __init__(self, key_fields: Tuple[str, ...], offset: int = 0) -> None:
        self.key_fields = key_fields
        self.offset = offset
        self._seen: set = set()

    def advance(self, page: _PageBase) -> Optional[list]:
        """Take a fetched page; return the unseen items, or ``None`` when the drain is over."""
        fresh = []
        for item in page.data:
            key = item_key(item, self.key_fields)
            if key not in self._seen:
                self._seen.add(key)
                fresh.append(item)
        if fresh:
            self.offset += len(page.data) - len(fresh)
            return fresh
        if not page.data or not page.has_more:
            return None
        self.offset += len(page.data)
        return []
