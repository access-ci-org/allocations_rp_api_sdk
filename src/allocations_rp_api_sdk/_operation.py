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

    def __repr__(self) -> str:
        return f"{type(self).__name__}({self.id})"


@dataclass(frozen=True, repr=False)
class QueueOperation(Operation):
    """A work-queue listing: ``drain_key`` names the fields that identify one entity."""

    drain_key: Tuple[str, ...]


@dataclass(frozen=True, repr=False)
class AckOperation(Operation):
    """A notification acknowledgement: the id is ``ack_field`` on an ``ack_item`` record."""

    ack_field: str
    ack_item: Type[RPModel]
