"""Python SDK for the ACCESS Allocations RP API.

``Client`` and ``AsyncClient`` expose every operation of the API as a typed
method grouped by resource; see the README and ``docs/`` for usage.
"""

from . import errors, models
from ._base import RPModel
from ._client import AsyncClient, Client
from ._paging import AsyncPage, Page
from ._revisions import new_idempotency_key, revision_of
from ._sentinels import NOT_GIVEN
from ._version import API_VERSION, __version__
from .errors import *  # noqa: F403

__all__ = [
    "API_VERSION",
    "AsyncClient",
    "AsyncPage",
    "Client",
    "NOT_GIVEN",
    "Page",
    "RPModel",
    "__version__",
    "errors",
    "models",
    "new_idempotency_key",
    "revision_of",
]
__all__ += errors.__all__
