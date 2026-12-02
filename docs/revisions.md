# Revisions

A record you edit carries a write revision. Send it back with the change so
the API can tell if the record moved since you read it. It is not an HTTP ETag.

- Every `update` and `delete` method has a required keyword `expected_revision`.
- `resource_user_states.set` (a PUT) takes it optionally: required only when it
  replaces an existing state.
- Creating (`POST`) needs none.

`expected_revision` accepts a string or any SDK record that carries one;
`revision_of(value)` is the function that resolves it:

| Value | Revision used |
| --- | --- |
| `str` | itself |
| a record with a non-empty `write_revision` (task queue items, action resources) | that field |
| a record with `source_revision` (decline previews, write-actions) | that field |
| an editable detail returned by `get` | the `meta.write_revision` kept on it |

```python
record = rp.project_accounts.get(5)
rp.project_accounts.update(5, rp_state="active", expected_revision=record)
```

Anything else raises `TypeError`. A missing revision is `RevisionRequiredError`
(428), a stale one `RevisionConflictError` (409). The SDK does not retry them:
re-read the record, decide whether the change still applies, and write again.

Detail and command results are the `data` model itself. `record.response` is the
`httpx.Response` (status, headers, `Location` after a create). Deleting returns
`None`.
