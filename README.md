# allocations-rp-api-sdk

A typed Python client for the ACCESS Allocations RP API. Authentication, paging,
write revisions, idempotency keys, retries and error codes are handled once;
every documented route is one method, on a synchronous `Client` and an
`AsyncClient`.

```sh
pip install allocations-rp-api-sdk   # Python 3.10+
```

## Configure

```python
from allocations_rp_api_sdk import Client

rp = Client(base_url="https://rp-api.example.org", site="my-site", api_key="...")
```

Or leave the arguments out and set `RP_API_URL`, `RP_API_SITE` and `RP_API_KEY`.
`base_url` is the service root without `/v1`; a trailing `/v1` is removed.
Missing values raise `ConfigurationError` when the client is built. The key is
never shown in `repr()` or in an exception message. Use the client as a
context manager (or call `close()`) to release connections.

```python
with Client() as rp:
    site = rp.me()          # also reads and remembers the site's page-size limits
    print(site.site_name, site.capabilities)
```

## Read

Collections have `list` (one page), `iter` (every record, following links) and,
for work queues, `drain`.

```python
page = rp.users.list(limit=50, name="smith", include_total=True)
page.data, page.pagination.total, page.links.next
page = page.next_page()                      # None after the last page

for project in rp.projects.iter(project_history=False):
    ...

project = rp.projects.get(789)               # path parameters are positional
```

Filters, sorting and `include` flags are keyword arguments with the API's own
names; values the API restricts are `Literal` types. Every route is in
[docs/reference.md](docs/reference.md).

## Write

Every PATCH and DELETE needs the revision of the record you read. Pass the
record itself or its revision string:

```python
mapping = rp.users.maps.get(42, 7)
rp.users.maps.update(42, 7, rp_person_id="local-42", expected_revision=mapping)
rp.users.maps.delete(42, 7, expected_revision=rp.users.maps.get(42, 7))
```

A stale revision raises `RevisionConflictError`; the SDK never re-reads and
resubmits for you. Optional body fields you leave out are not sent, and an
explicit `None` is sent as `null`. For writes you may need to repeat safely, send an idempotency key:

```python
from allocations_rp_api_sdk import new_idempotency_key

key = new_idempotency_key()          # store it before the first attempt
rp.resource_user_accounts.create(..., idempotency_key=key)
```

See [revisions](docs/revisions.md) and [idempotency](docs/idempotency.md).

## Work a queue

`drain` re-reads the queue from the front after each batch and yields every
entity at most once, so answering an item (which removes it) never skips or repeats work.

```python
for task in rp.tasks.unmapped_users.drain():
    rp.users.maps.create(task.person_id, rp_person_id=lookup(task))

for note in rp.notifications.modified_users.drain():
    process(note)
    rp.notifications.modified_users.acknowledge(note)
```

See [paging and queues](docs/paging.md) and [notifications](docs/notifications.md).

## Async

```python
import asyncio
from allocations_rp_api_sdk import AsyncClient

async def main():
    async with AsyncClient() as rp:
        await rp.me()
        async for task in rp.tasks.unmapped_users.drain():
            await rp.users.maps.create(task.person_id, rp_person_id="x")
        page = await rp.users.list(limit=10)

asyncio.run(main())
```

`list` and every call are awaited; `iter` and `drain` are used with `async for`.

## Errors

Every exception derives from `RPAPIError`; status errors carry `status`,
`code`, `message`, `field_errors` and `request_id`. See [errors](docs/errors.md)
and [retries](docs/retries.md).

## More

- [docs/index.md](docs/index.md): all documentation
- [docs/sandbox.md](docs/sandbox.md): testing an integration against a sandbox deployment
- [PLAN.md](PLAN.md): design and status

## Development

```sh
uv sync
uv run pytest
uv run python scripts/generate.py    # after changing spec/ or scripts/surface.py
```

`models/_generated.py`, `_operations.py`, `resources/_sync.py`,
`resources/_async.py` and `docs/reference.md` are generated; a test fails
when they differ from a fresh run. The naming of methods lives in
`scripts/surface.py`; the generator refuses a spec operation it has not been
told about. Integration tests (`tests/integration`) run only with
`RP_API_INTEGRATION=1` and `RP_API_URL`, `RP_API_SITE`, `RP_API_KEY` set.
