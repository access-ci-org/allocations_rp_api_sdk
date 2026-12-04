# Retries

| Situation | Retried? |
| --- | --- |
| GET: connection error, timeout, 503, 429 | yes, exponential backoff with jitter; `Retry-After` is honoured |
| write with an `idempotency_key`: same failures | yes, same key |
| write without an `idempotency_key` | never |
| any other 4xx, including 409 and 428 | never |
| 500 | never |

`max_retries` (default 2) is a `Client`/`AsyncClient` argument. When retries are
exhausted the last response is raised as its usual error (`RateLimitedError`,
`ServerError`) or, for connection failures, `TransportError`. A
`TransportError` message ends with what to do next: "retry the request" for a
GET or a keyed write, and "the request may have been applied, so check before
repeating it" for a write without a key.

A `Retry-After` longer than the 30 second backoff cap is not waited for: the
429 or 503 is raised at once so the caller can decide.

A connection cut while the body streams (`httpx.RemoteProtocolError`) is a
connection failure like any other: replay-safe requests retry it, and when the
attempts run out it raises `IncompleteResponseError`. A 200 whose body is not
complete JSON is not retried automatically; it raises `IncompleteResponseError`
and a replay-safe call can be repeated by the caller.

Redirects are never followed, whatever the `http_client` is configured to do,
so the API key cannot be forwarded to another origin.
