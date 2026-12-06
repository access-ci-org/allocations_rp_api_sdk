# Errors

Errors from the API, the network and client settings derive from `RPAPIError`.
Invalid arguments to a call (a blank path argument, a malformed
`idempotency_key`, a missing `expected_revision`) raise `ValueError` or
`TypeError` before anything is sent.

```
RPAPIError
  ConfigurationError           missing or invalid client settings (also a ValueError)
  TransportError               no usable response: network, timeout
    IncompleteResponseError    cut-off body, or a collection without pagination
  ResponseValidationError      a response did not match its model
  APIStatusError               status, code, message, field_errors, request_id, response
    BadRequestError            400 missing_credentials, bad_request
    AuthenticationError        401 invalid_credentials, unauthorized
    PermissionDeniedError      403 site_forbidden
      ReadOnlyKeyError                key_read_only
    NotFoundError              404 not_found (also another site's record)
    MethodNotAllowedError      405
    ConflictError              409
      DuplicateRecordError            duplicate_record
      IntegrityConflictError          integrity_conflict
      RevisionConflictError           write_revision_conflict
      IdempotencyKeyConflictError     idempotency_key_conflict
      NotificationVersionConflictError notification_version_conflict
    UnprocessableEntityError   422 validation_error
    RevisionRequiredError      428 write_revision_required
    RateLimitedError           429 rate_limited
    ServerError                5xx internal_error, service_unavailable, write_busy,
                                   database_busy
```

The class is chosen by the stable `code` first, then by status, so a code added
later still lands in the right status class (409 `account_declined` is a
`ConflictError`; an unknown 5xx is a `ServerError`; any other status is a plain
`APIStatusError`). Branch on `error.code` for the exact reason.

A site can hold a read-only API key. With one, every read works and every write,
a dry run included, raises `ReadOnlyKeyError` before the API changes anything. It
is a `PermissionDeniedError`, so code that already catches that keeps working.
`rp.me().key_access` is `"full"` or `"read"`, so a program can check the key it
was given before it tries a write.

`error.field_errors` is a tuple of `FieldError(location, code, message)`, the same
model the API documents; import it from `allocations_rp_api_sdk.errors`.
`error.request_id` matches the `X-Request-ID` header; quote it to support. The
API key and any credentials in the URL are removed from messages.
