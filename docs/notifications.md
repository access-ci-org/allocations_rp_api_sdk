# Notifications

`notifications.modified_users`, `modified_projects`, `merged_users` and
`suspended_users` list what changed. Each has `list`, `iter`, `drain` and
`acknowledge`; `notifications.summary()` shows counts.

Acknowledging uses the notification version you read, not `Expected-Revision`:

```python
for note in rp.notifications.modified_users.drain():
    process(note)
    rp.notifications.modified_users.acknowledge(note)       # the record supplies id and version

rp.notifications.suspended_users.acknowledge(12, notification_version=3)
rp.notifications.merged_users.acknowledge(note)             # merged users send no body
```

`acknowledge(notification_or_id, *, notification_version=None)`: pass the
record, or its id plus `notification_version` where the API requires one
(modified users, modified projects, suspended users). A record that cannot
supply an id, or an id without a required version, raises `TypeError`. If the
notification changed since you read it, `NotificationVersionConflictError` is
raised; read it again and process the current version.
