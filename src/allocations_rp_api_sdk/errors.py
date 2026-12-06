"""Exception tree. Every exception derives from :class:`RPAPIError`."""

from __future__ import annotations

from typing import Any, Optional
from urllib.parse import urlsplit, urlunsplit

import httpx

from .models import FieldError

__all__ = [
    "APIStatusError",
    "AuthenticationError",
    "BadRequestError",
    "ConfigurationError",
    "ConflictError",
    "DuplicateRecordError",
    "FieldError",
    "IdempotencyKeyConflictError",
    "IncompleteResponseError",
    "IntegrityConflictError",
    "MethodNotAllowedError",
    "NotFoundError",
    "NotificationVersionConflictError",
    "PermissionDeniedError",
    "RPAPIError",
    "RateLimitedError",
    "ReadOnlyKeyError",
    "ResponseValidationError",
    "RevisionConflictError",
    "RevisionRequiredError",
    "ServerError",
    "TransportError",
    "UnprocessableEntityError",
]


class RPAPIError(Exception):
    """Base class of every error the SDK raises."""


class ConfigurationError(RPAPIError, ValueError):
    """Required client settings are missing or invalid."""


class TransportError(RPAPIError):
    """The request failed before a usable response arrived (network, timeout)."""


class IncompleteResponseError(TransportError):
    """A 200 body was cut off or is not the documented envelope."""


class ResponseValidationError(RPAPIError):
    """A response body did not match the SDK's model for it."""


def _clean_url(url: Any) -> str:
    parts = urlsplit(str(url))
    host = parts.hostname or ""
    if parts.port:
        host = f"{host}:{parts.port}"
    return urlunsplit((parts.scheme, host, parts.path, parts.query, ""))


class APIStatusError(RPAPIError):
    """The API answered with an error status."""

    def __init__(
        self,
        *,
        status: int,
        code: Optional[str] = None,
        message: Optional[str] = None,
        field_errors: tuple = (),
        request_id: Optional[str] = None,
        method: Optional[str] = None,
        url: Optional[str] = None,
        response: Optional[httpx.Response] = None,
    ) -> None:
        self.status = status
        self.code = code
        self.message = message or ""
        self.field_errors = tuple(field_errors)
        self.request_id = request_id
        self.method = method
        self.url = _clean_url(url) if url else None
        self.response = response
        super().__init__(self._describe())

    def __reduce__(self) -> tuple:
        fields = {
            "status": self.status,
            "code": self.code,
            "message": self.message,
            "field_errors": self.field_errors,
            "request_id": self.request_id,
            "method": self.method,
            "url": self.url,
        }
        return (_restore, (type(self), fields))

    def _describe(self) -> str:
        where = f"{self.method} {self.url}: " if self.method and self.url else ""
        head = f"{where}{self.status}"
        if self.code:
            head += f" {self.code}"
        text = f"{head}: {self.message}" if self.message else head
        if self.request_id:
            text += f" (request {self.request_id})"
        return text


def _restore(cls: type, fields: dict) -> "APIStatusError":
    return cls(**fields)


class BadRequestError(APIStatusError):
    """400: missing_credentials, bad_request."""


class AuthenticationError(APIStatusError):
    """401: invalid_credentials, unauthorized."""


class PermissionDeniedError(APIStatusError):
    """403: site_forbidden."""


class ReadOnlyKeyError(PermissionDeniedError):
    """403 key_read_only: a read-only API key sent a request that changes data."""


class NotFoundError(APIStatusError):
    """404: not_found (also another site's record)."""


class MethodNotAllowedError(APIStatusError):
    """405: method_not_allowed."""


class ConflictError(APIStatusError):
    """409."""


class DuplicateRecordError(ConflictError):
    """duplicate_record."""


class IntegrityConflictError(ConflictError):
    """integrity_conflict."""


class RevisionConflictError(ConflictError):
    """write_revision_conflict: the record changed since it was read."""


class IdempotencyKeyConflictError(ConflictError):
    """idempotency_key_conflict: the key was used for a different request."""


class NotificationVersionConflictError(ConflictError):
    """notification_version_conflict: the notification changed since it was read."""


class UnprocessableEntityError(APIStatusError):
    """422: validation_error."""


class RevisionRequiredError(APIStatusError):
    """428: write_revision_required."""


class RateLimitedError(APIStatusError):
    """429: rate_limited."""


class ServerError(APIStatusError):
    """5xx: internal_error, service_unavailable, write_busy, database_busy."""


CODE_CLASSES = {
    "missing_credentials": BadRequestError,
    "bad_request": BadRequestError,
    "invalid_credentials": AuthenticationError,
    "unauthorized": AuthenticationError,
    "site_forbidden": PermissionDeniedError,
    "key_read_only": ReadOnlyKeyError,
    "not_found": NotFoundError,
    "method_not_allowed": MethodNotAllowedError,
    "duplicate_record": DuplicateRecordError,
    "integrity_conflict": IntegrityConflictError,
    "write_revision_conflict": RevisionConflictError,
    "idempotency_key_conflict": IdempotencyKeyConflictError,
    "notification_version_conflict": NotificationVersionConflictError,
    "validation_error": UnprocessableEntityError,
    "write_revision_required": RevisionRequiredError,
    "rate_limited": RateLimitedError,
    "internal_error": ServerError,
    "service_unavailable": ServerError,
    "write_busy": ServerError,
    "database_busy": ServerError,
}

STATUS_CLASSES = {
    400: BadRequestError,
    401: AuthenticationError,
    403: PermissionDeniedError,
    404: NotFoundError,
    405: MethodNotAllowedError,
    409: ConflictError,
    422: UnprocessableEntityError,
    428: RevisionRequiredError,
    429: RateLimitedError,
}


def error_class(status: int, code: Optional[str]) -> type:
    """Pick the exception class: by the stable ``code`` first, then by status."""
    if code in CODE_CLASSES:
        return CODE_CLASSES[code]
    if status in STATUS_CLASSES:
        return STATUS_CLASSES[status]
    if status >= 500:
        return ServerError
    return APIStatusError


def _scrub(text: str, secrets: tuple) -> str:
    for secret in secrets:
        if secret:
            text = text.replace(secret, "***")
    return text


def _location(value: Any) -> list:
    """A field path as a list of names and indexes; a bare string is one step, not its characters."""
    if value is None:
        return []
    if isinstance(value, (str, int)):
        return [value]
    if isinstance(value, (list, tuple)):
        return [item if isinstance(item, (str, int)) else str(item) for item in value]
    return [str(value)]


def _text(body: dict, name: str) -> Optional[str]:
    value = body.get(name)
    return value if isinstance(value, str) else None


def error_from_response(response: httpx.Response, secrets: tuple = ()) -> APIStatusError:
    """Build the exception for an error response."""
    code: Optional[str] = None
    message: Optional[str] = None
    request_id: Optional[str] = None
    field_errors: list = []
    try:
        body = response.json()
    except ValueError:
        body = None
    if isinstance(body, dict):
        code, message, request_id = _text(body, "code"), _text(body, "message"), _text(body, "request_id")
        for item in body.get("field_errors") or []:
            if isinstance(item, dict):
                field_errors.append(
                    FieldError(
                        location=_location(item.get("location")),
                        code=str(item.get("code") or ""),
                        message=_scrub(str(item.get("message") or ""), secrets),
                    )
                )
    else:
        message = response.text[:200] or response.reason_phrase
    request_id = request_id or response.headers.get("x-request-id")
    method, url = response.request.method, str(response.request.url)
    return error_class(response.status_code, code)(
        status=response.status_code,
        code=code,
        message=_scrub(message, secrets) if message is not None else None,
        field_errors=tuple(field_errors),
        request_id=request_id,
        method=method,
        url=url,
        response=response,
    )
