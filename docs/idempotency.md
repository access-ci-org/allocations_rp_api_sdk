# Idempotency

Operations that accept an `Idempotency-Key` take `idempotency_key: str | None`.
The API replays the first successful result for 24 hours per site and
operation. Reusing a key with a different payload, target, extras or revision
is `IdempotencyKeyConflictError` (409).

```python
from allocations_rp_api_sdk import new_idempotency_key

key = new_idempotency_key()     # persist it before the first attempt
rp.users.maps.create(1, rp_person_id="a", idempotency_key=key)
```

A key must be a string of 1 to 200 printable ASCII characters (space to `~`),
with spaces allowed only inside, not at either end. Anything else raises `ValueError` (`TypeError` if it is not
a string) before a request is sent. `new_idempotency_key()` always returns a
valid key. Leaving `idempotency_key` out, or passing `None`, sends no header.

With a key, the SDK retries the write after a connection error, 429 or 503, with
the same key and body. Without one a write is retried only when the service
refused it untouched (a 429, or a 503 with code `write_busy`); after any other
failure the outcome is unknown. If you retry yourself after a crash,
reuse the key you stored.
