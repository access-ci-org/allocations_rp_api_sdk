"""Base class of every generated response model."""

from __future__ import annotations

from typing import TYPE_CHECKING

from pydantic import BaseModel, ConfigDict, PrivateAttr

if TYPE_CHECKING:
    import httpx


class RPModel(BaseModel):
    """A response record.

    Unknown fields are kept, so a server that adds a field never breaks an
    older SDK. Detail and command results also carry the ``httpx.Response``
    they came from (``.response``) and, for editable detail reads, the write
    revision from ``meta.write_revision`` (pass the record itself as
    ``expected_revision``). Equality compares fields only. A pickled record keeps
    its revision but not its response, so ``.response`` is ``None`` after unpickling.
    """

    model_config = ConfigDict(extra="allow")

    _response: "httpx.Response | None" = PrivateAttr(default=None)
    _meta_revision: str | None = PrivateAttr(default=None)

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, RPModel):
            return NotImplemented
        return (
            type(self) is type(other)
            and self.__dict__ == other.__dict__
            and self.__pydantic_extra__ == other.__pydantic_extra__
        )

    def __getstate__(self) -> dict:
        state = super().__getstate__()
        state["__pydantic_private__"] = {**state["__pydantic_private__"], "_response": None}
        return state

    @property
    def response(self) -> "httpx.Response | None":
        """The HTTP response this record was parsed from, when it came from a call."""
        return self._response
