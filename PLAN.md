# RP API Python SDK: implementation plan

Status: implemented as 0.1.0 (see the end of this file for what differs from the
plan). The text below is the design the implementation follows.

This plan carries forward the proposal published in the service's developer
guide (`docs/developers_guide/python-sdk.html` in the rp_api repo) and updates
it to the contract as it now stands: collection envelopes, write revisions,
idempotency keys, notification versions, and stable error codes. The
authoritative contract is the service's `design/RP API Public Response
Contract.md` and the vendored `spec/openapi.json`.

## Goals

- Turn each documented HTTP call into one typed method call. The surface
  mirrors the API one-to-one: no endpoint is hidden, invented or merged.
- Do the contract's fiddly parts once and correctly: auth headers, paging,
  revisions, idempotency keys, notification versions and error codes.
- Never be a gatekeeper. Every method maps to one request, the raw
  `httpx.Response` stays reachable, and the client never refreshes a revision
  and retries a write on the caller's behalf.
- Be the foundation of the reference implementation
  (`../reference_implementation`), which is its first real consumer.

Non-goals for 1.0: a CLI, non-Python clients, and caching.

## Package layout

```
sdk/
  pyproject.toml            hatchling; runtime deps httpx + pydantic only
  spec/openapi.json         pinned spec snapshot (see spec/README.md)
  scripts/generate_models.py
  src/allocations_rp_api_sdk/
    __init__.py             Client, AsyncClient, errors, Page, __version__
    _config.py              settings resolution (args, then environment)
    _transport.py           sync/async httpx wrappers: auth, retries, error mapping
    _paging.py              Page[T], iterate(), drain_queue()
    _writes.py              Revision / idempotency helpers
    errors.py               exception tree
    models/
      _generated.py         datamodel-code-generator output, committed, never edited
      __init__.py           curated re-exports and hand-written enums
    resources/              one module per namespace, sync + async classes
      users.py  mappings.py  resource_user_accounts.py  resource_user_states.py
      resource_user_summary.py  projects.py  project_accounts.py
      project_account_users.py  project_users.py  allocations.py  actions.py
      action_resources.py  publications.py  resources.py  tasks.py
      notifications.py  lookups.py  site.py
  tests/
    unit/                   respx-mocked request shape and error mapping
    contract/               models vs docs/response-contract-examples.json
    integration/            opt-in, against a running rp_api test server
  docs/                     quickstart, concepts, generated API reference
```

Distribution name `allocations-rp-api-sdk`, import name `allocations_rp_api_sdk`.

## Client and configuration

```python
from allocations_rp_api_sdk import Client

rp = Client()  # RP_API_URL, RP_API_SITE, RP_API_KEY from the environment
rp = Client(base_url="https://rp-api.example.org", site="NCSA", api_key=key)
```

- `base_url` is the service root, **without** `/v1`. The SDK adds the
  version prefix, and `links.next` / `links.previous` are relative URLs that
  already include `/v1`, so they resolve against the root. (The proposal's
  example put `/v1` in `base_url`; that would double the prefix on links.)
- Resolution order: explicit argument, then environment. Missing values fail
  at construction with a clear message, not on the first request.
- `XA-SITE` and `XA-API-KEY` are attached by the transport. The key is never
  logged, never in `repr()`, and never in exception text.
- `User-Agent: allocations-rp-api-sdk/<version> (api <API_VERSION>)`.
- Context manager closes the underlying `httpx.Client`; callers may pass their
  own `httpx.Client` for proxies, TLS settings or test transports.
- `rp.me()` returns site identity, capabilities and effective collection
  limits. Clients can call it at startup to fail fast on a bad key or a site
  that is not yet on the RP API process.

## Responses and models

- Models are generated from `spec/openapi.json` with
  datamodel-code-generator into `models/_generated.py` and committed. A CI job
  regenerates and fails on an unreviewed diff.
- Response models allow extra fields (`extra="allow"`), so a server that adds
  a field never breaks an older SDK. Request models forbid extras, matching the
  server.
- Detail reads return the record. Editable detail reads return the record plus
  its revision, exposed as `record.write_revision` from `meta.write_revision`,
  so the next write can take it without the caller digging into envelopes.
- Every result keeps `.response` (status, headers, `X-Request-ID`) available.
- Hand-written `StrEnum`s for the small, stable state vocabularies
  (`rp_state` values for accounts, memberships and action resources;
  `rp_operation`; resource user states). Methods accept the enum or a plain
  string; the API's 422 remains the source of truth. This settles the
  proposal's open question in favour of enums without making them a gate.

## Collections and paging

Every collection returns `{data, pagination, links}`. The SDK offers three ways
to read one, each matching a pattern the contract prescribes:

| Call | Behaviour | Use for |
| --- | --- | --- |
| `rp.users.list(limit=100, ...)` | one request, returns `Page[T]` with `.data`, `.pagination`, `.links`, `.next_page()` | UI-style paging, totals |
| `rp.users.iter(...)` | follows `links.next` until null, yields records | read-only browsing |
| `rp.tasks.unmapped_users.drain(...)` | re-requests offset 0 after each batch | working a queue whose items disappear when answered |

Rules the SDK enforces:

- `list()`, `iter()` and `drain()` send a `limit` unless the caller passes
  `limit=None`, clamped to the effective max from `/v1/me` when known. The
  default page size matches the server's streaming threshold:
  1000, or 500 when `user_history` or `project_history` is requested. The
  server streams any result over that size, whether or not `limit` was sent,
  and a streamed body can end as truncated JSON after the first batch; at the
  default size every page is buffered, so a failure returns an error status
  instead of a cut-off body. A caller can still get a streamed response
  explicitly with `list(limit=None)` or a large `limit`; a JSON decode failure
  or a body without `pagination` then raises `IncompleteResponseError` instead
  of returning partial data, and the caller should retry.
- `drain()` takes a skip set. Items the caller could not finish are counted and
  the next request uses `offset = skipped`, so a persistent failure never turns
  into a busy loop. An unchanged batch with nothing processed stops the drain.
- Filters, includes and sorting are typed keyword arguments generated from the
  spec. Include flags stay named booleans (`user_history=True`), as in the API.

## Writes, revisions and retries

The SDK must not refresh a revision and resubmit on conflict. The caller (or
its operator) decides what to do with a changed record.

- Every PATCH, every DELETE, and a PUT that replaces an existing resource-user
  state take a required keyword `expected_revision`. It accepts the string or
  any record carrying `write_revision` (a detail record, a task queue item, an
  action's `resources[]` entry, an allocation's `allocating_action`, or a
  decline preview's `source_revision`).
- Every mapping, username and RP-state write takes `idempotency_key`. The
  default is `None` (no header). `allocations_rp_api_sdk.new_idempotency_key()` returns a UUID
  for callers who persist it before the first attempt; the reference
  implementation does exactly that.
- Notification acknowledgements take `notification_version`, required where
  the API requires it (modified users, modified projects, suspensions); merge
  acknowledgements have no body. They accept the notification record itself:
  `rp.notifications.modified_users.acknowledge(user)`.
- Write guidance is exposed as plain reads:
  `rp.project_accounts.write_actions(id)`,
  `rp.project_accounts.decline_preview(id)`.

### Automatic retries

| Situation | Retried? |
| --- | --- |
| GET on connect error, timeout, 503, 429 | yes, exponential backoff with jitter, honour `Retry-After` |
| Write with an `idempotency_key` on the same failures | yes, same key and same revision |
| Write without an `idempotency_key` | never (outcome unknown; raise) |
| Any 4xx other than 429, including 409 and 428 | never |
| 500 | never |

Retry count and backoff are client settings (`max_retries=2` by default).

## Errors

All exceptions derive from `RPAPIError`. Status errors carry `status`,
`code`, `message`, `field_errors`, `request_id` and the request method and
URL (credentials stripped). Dispatch is by the stable `code` first, then by
status, so new codes still land in the right status class.

```
RPAPIError
  TransportError                     network, timeout
    IncompleteResponseError          truncated streamed JSON
  APIStatusError
    BadRequestError         400      missing_credentials, bad_request
    AuthenticationError     401/403  invalid_credentials, unauthorized
    PermissionDeniedError   403      site_forbidden
    NotFoundError           404      not_found (also another site's record)
    ConflictError           409
      DuplicateRecordError           duplicate_record
      IntegrityConflictError         integrity_conflict
      RevisionConflictError          write_revision_conflict
      IdempotencyKeyConflictError    idempotency_key_conflict
      NotificationVersionConflictError  notification_version_conflict
    RevisionRequiredError   428      write_revision_required
    UnprocessableEntityError 422     validation_error
    RateLimitedError        429
    ServerError             5xx      internal_error, service_unavailable
```

## Namespaces

Generated from the spec's tags and paths, with hand-chosen method names. The
full route-to-method table lives in `docs/reference.md` and is checked in CI
against the spec (every operation must be mapped exactly once).

| Namespace | Methods (sketch) |
| --- | --- |
| `site` | `me()` |
| `users` | `list iter get update write_actions` |
| `users.maps` | `list get create update delete write_actions` |
| `projects` | `list iter get actions allocations publications` |
| `projects.map` | `get create update delete write_actions` |
| `project_accounts` | `list iter get update write_actions decline_preview` |
| `project_account_users` | `list iter get update write_actions` |
| `project_users` | `list iter` |
| `allocations` / `actions` | `list iter get` |
| `action_resources` | `get update write_actions` |
| `resource_user_accounts` | `list iter get create update delete write_actions` |
| `resource_user_states` | `list iter get set clear sync write_actions` |
| `resource_user_summary` | `list iter` |
| `publications` / `resources` | `list iter get` |
| `tasks` | `todo()`, and per queue (`unmapped_users`, `unmapped_projects`, `new_allocations`, `new_actions`, `deactivate_project_accounts`, `reactivate_project_accounts`, `add_project_account_users`, `remove_project_account_users`): `list iter drain` |
| `notifications` | `summary()`, and per queue (`modified_users`, `modified_projects`, `merged_users`, `suspended_users`): `list iter drain acknowledge` |
| `lookups` | one `list`/`iter` pair per lookup table |

`AsyncClient` has the identical surface with `async def` / `async for`.
Both are built from one implementation: resource classes describe requests
and parse responses; only the transport differs.

## Prerequisites in the service repo (Phase 0)

Done in the service working tree (not yet committed there):

1. Explicit `operationId`s from one table, `OPERATION_IDS` in
   `shared/docs.py` (`list_users`, `update_project_account`,
   `acknowledge_modified_user_notification`, ...). App startup fails if a
   route has none.
2. Envelope components named after their item (`UserCollection`,
   `UserDetailDocument`, `EditableUserDetailDocument`) instead of
   `CollectionResponse_UserResponse_` (`shared/openapi.py`).
3. Accurate per-operation contracts: `Expected-Revision` and 428 appear only
   on PATCH, DELETE and the resource-user-state PUT; reads list no 409; the
   unreachable 405 is gone.
4. Every tag described (adds "Write guidance").

Still open: `servers` metadata (needs the public URLs) and a version policy
for `info.version`. Every operation already had a typed response schema.

## Delivery phases

Each phase is usable on its own.

1. **Phase 0, spec hardening** (service repo): the items above; mostly done.
2. **Phase 1, core and the user loop**: config, sync transport, errors,
   `Page`/`iter`/`drain`, generated models; `site`, `users`, `users.maps`,
   `resource_user_accounts`, `resource_user_states`, `resource_user_summary`,
   `tasks.unmapped_users`, `notifications.modified_users|merged_users|suspended_users`.
   Enough to run the user half of the reference implementation.
3. **Phase 2, full surface**: projects, accounts, memberships, allocations,
   actions, action resources, publications, resources, lookups, remaining
   task and notification queues, write guidance. Enough for the whole
   reference implementation.
4. **Phase 3, async and retries**: `AsyncClient`, retry policy,
   `Retry-After`, the integration suite against a local server.
5. **Phase 4, publish 1.0**: docs site, CI codegen guard, PyPI release,
   update the developer guide page from proposal to documentation.

## Testing

- Unit: respx-mocked transport asserting method, path, query, headers
  (auth, `Expected-Revision`, `Idempotency-Key`) and body for every method,
  and error mapping for every documented code.
- Contract: parse every entry of the service's
  `docs/response-contract-examples.json` with the generated models.
- Integration (opt-in, `RP_API_INTEGRATION=1`): run against a local rp_api
  server on the `rp_api_test` database; exercise one read, one write with a
  revision, a 409 conflict, an idempotent replay and a notification
  acknowledgement.

## Open questions

1. PyPI: confirm `allocations-rp-api-sdk` is available and who owns the project.
2. GitHub home: an ACCESS-CI organization repo alongside the service?
3. License: amieclient is Apache-2.0; same here?
4. Minimum Python: 3.10 proposed (the service itself needs 3.12).
5. Should `drain()` live on the SDK, or only in the reference implementation?
   Proposed: SDK, since every automation client needs the offset-0 rule.

## Status of 0.1.0

Built: the full surface (all 91 operations plus the 9 sandbox-only ones), sync
and async clients, retries, `Page`/`iter`/`drain`, the revision and idempotency
helpers, a generator that fails on an unmapped spec operation, and tests for
every operation on both clients.

Differences from the plan above:

- Request bodies are keyword arguments, not request models, so there are no
  request models to forbid extras on; the API stays the validator.
- No hand-written `StrEnum`s: values the spec restricts are `Literal` types, and
  response models accept values the SDK does not know yet.
- Editable detail reads keep their revision privately; pass the record itself as
  `expected_revision` (or use `revision_of`) rather than reading
  `record.write_revision`.
- Added `MethodNotAllowedError`, `ResponseValidationError` and
  `ConfigurationError` to the error tree.
- `tasks.todo` and `notifications.summary` are single `Page` methods.
- Python is pinned to 3.12 for development (`.python-version`); the package
  supports 3.10 and later.
- `me()` is one hand-written method on the client, not `site.me`; it caches the
  page-size maxima, and the first default-limit collection call reads it once.
- A `Retry-After` longer than the backoff cap raises instead of sleeping, and
  redirects are never followed, so the API key is not forwarded.
- `merged_users.acknowledge` takes no `notification_version`; the others take
  the record or an id with the version, and a record of another type is a
  `TypeError`.
- Operation facts (body, revision, kind) are enums in `_operation.py`; the
  sentinels `NOT_GIVEN` and `DEFAULT_LIMIT` are members of one `Sentinel` enum.
- `errors.FieldError` is the generated model, re-exported.
