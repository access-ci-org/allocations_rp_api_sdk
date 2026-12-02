"""Edit revisions and idempotency keys."""

from __future__ import annotations

import uuid
from typing import Union

from ._base import RPModel

Revision = Union[str, RPModel]


def new_idempotency_key() -> str:
    """Return a fresh idempotency key. Persist it before the first attempt and reuse it for retries."""
    return str(uuid.uuid4())


def revision_of(value: Revision) -> str:
    """Resolve an ``Expected-Revision`` value.

    A string is used as is. A record supplies its non-None ``write_revision``
    field (task queue items, action resources), else its ``source_revision``
    (decline previews and write actions), else the ``meta.write_revision`` kept
    from the detail read that produced it.
    """
    if isinstance(value, str):
        return value
    if isinstance(value, RPModel):
        for name in ("write_revision", "source_revision"):
            found = getattr(value, name, None)
            if isinstance(found, str) and found:
                return found
        if value._meta_revision:
            return value._meta_revision
    raise TypeError(
        f"cannot take a revision from {type(value).__name__}; "
        "pass the revision string, or a record read with a write revision"
    )
