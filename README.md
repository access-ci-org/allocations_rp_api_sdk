# allocations-rp-api-sdk: Python SDK for the ACCESS Allocations RP API

A small, typed client for the Allocations RP API: auth headers, paging,
write revisions, idempotency keys and error codes handled once, with one
method per documented endpoint.

**Status:** pre-alpha, nothing implemented yet. See [PLAN.md](PLAN.md).

```python
from allocations_rp_api_sdk import Client

with Client() as rp:  # RP_API_URL, RP_API_SITE, RP_API_KEY
    for user in rp.tasks.unmapped_users.drain(limit=100):
        ...
```

## Layout

- `src/allocations_rp_api_sdk/`: the package
- `spec/openapi.json`: pinned API spec that models are generated from
- `docs/`: user documentation
- `tests/`: unit, contract and (opt-in) integration tests

## Development

```sh
uv sync
uv run pytest
```
