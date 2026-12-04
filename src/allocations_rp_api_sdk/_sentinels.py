"""Sentinel values that tell "not passed" apart from an explicit ``None``."""

from __future__ import annotations

from enum import Enum
from typing import Final, Literal


class Sentinel(Enum):
    """``NOT_GIVEN`` marks an optional body field the caller left unset: it is
    omitted from the request, while an explicit ``None`` is sent as JSON null.
    ``DEFAULT_LIMIT`` marks a ``limit`` the caller did not pass, so the SDK
    picks a page size.
    """

    NOT_GIVEN = "NOT_GIVEN"
    DEFAULT_LIMIT = "DEFAULT_LIMIT"

    def __repr__(self) -> str:
        return self.value

    def __bool__(self) -> bool:
        return self is not Sentinel.NOT_GIVEN


NOT_GIVEN: Final = Sentinel.NOT_GIVEN
DEFAULT_LIMIT: Final = Sentinel.DEFAULT_LIMIT
NotGiven = Literal[Sentinel.NOT_GIVEN]
DefaultLimit = Literal[Sentinel.DEFAULT_LIMIT]
