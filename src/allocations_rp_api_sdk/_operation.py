"""The data the runtime needs to know about one API operation."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import FrozenSet, Optional, Tuple, Type

from ._base import RPModel


class Kind(Enum):
    COLLECTION = "collection"
    DOCUMENT = "document"
    EMPTY = "empty"


class Body(Enum):
    NONE = "none"
    OPTIONAL = "optional"
    REQUIRED = "required"


class ExpectedRevision(Enum):
    REQUIRED = "required"
    OPTIONAL = "optional"


@dataclass(frozen=True)
class Operation:
    id: str
    method: str
    path: str
    path_params: Tuple[str, ...]
    body: Body
    revision: Optional[ExpectedRevision]
    kind: Kind
    model: Optional[Type[RPModel]]
    history_params: FrozenSet[str]
    drain_key: Optional[Tuple[str, ...]] = None
    ack_field: Optional[str] = None
    ack_item: Optional[Type[RPModel]] = None

    def __repr__(self) -> str:
        return f"Operation({self.id})"
