# Paging and queues

Every collection returns `{data, pagination, links}`. Three calls read one.

| Call | Behaviour |
| --- | --- |
| `rp.users.list(limit=100, ...)` | one request; returns a `Page` with `data`, `pagination`, `links`, `response`, `has_more` and `next_page()` |
| `rp.users.iter(...)` | follows `links.next` until it is null and yields records |
| `rp.tasks.unmapped_users.drain(...)` | work queues only: see below |

`tasks.todo` and `notifications.summary` are single summary pages with only
`list`-style access.

## Page size

- By default the SDK sends `limit=1000`, or `500` when `user_history` or
  `project_history` is true. Those are the sizes up to which the server buffers
  a response instead of streaming it.
- The default is also lowered to the operation's configured maximum, so it is
  never rejected. The first call that uses the default reads `rp.me()` once to
  learn the maxima; call `rp.me()` yourself to refresh them. An explicit `limit`
  never triggers that read.
- An explicit `limit` is sent as given. Above 1000 (500 with history) the
  server streams the result.
- `limit=None` sends no `limit`, which asks for the complete collection after
  `offset`. Prefer paging for large collections.

A 200 whose body is cut off, or a collection body without `pagination`, raises
`IncompleteResponseError`; retry the request. Pages at the default size are
buffered by the server, so this only happens for streamed results.

## Draining a queue

Answering a task or acknowledging a notification removes it, so reading the
next page by offset would skip records. `drain` therefore:

1. fetches at `offset` (default 0) and yields every record it has not yielded
   before;
2. advances the offset only by the number of records on the page it had
   already yielded (items you did not remove stay at the front);
3. if the page had nothing new, stops when `has_more` is false, otherwise moves
   past the page.

Each entity is yielded at most once, and an item you cannot process never
causes a busy loop.

`drain` is complete for one run only when it is the only process changing the
queue and new items are added at the end. The offset counts items it has
already yielded and you left in place, so two things can make it skip items in
that run:

- another worker, or someone in the web UI, removes an item `drain` yielded and
  you left in place; the queue shifts forward and the item after the offset is
  passed over;
- a new item sorts ahead of the offset.

Nothing is lost: a skipped item stays in the queue until it is answered, and
the next `drain` starts from offset 0 and yields it. Run `drain` on a schedule
(every few minutes, say) and treat each run as one pass, not a guarantee that
the queue is empty afterwards. To work a queue from several processes, give
each its own items (for example by resource) or accept that each pass may leave
some for the next. Entities are identified by their id (`person_id`,
`project_id`, `allocation_id`, `action_id`, `project_account_id`,
`project_account_user_id`, `rp_state_exception_id`, `merged_user_id`,
`suspension_id`); modified-user, modified-project and suspended-user
notifications also include `notification_version`, so a new version of the same
record is yielded again.

The queues are `tasks.unmapped_users`, `unmapped_projects`, `new_allocations`,
`new_actions`, `deactivate_project_accounts`, `reactivate_project_accounts`,
`add_project_account_users`, `remove_project_account_users`, `exceptions`, and
`notifications.modified_users`, `modified_projects`, `merged_users`,
`suspended_users`.
