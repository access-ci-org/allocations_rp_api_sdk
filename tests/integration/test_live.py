"""Run against a real deployment (a sandbox is ideal): RP_API_INTEGRATION=1 RP_API_URL=... RP_API_SITE=... RP_API_KEY=... uv run pytest tests/integration"""

import pytest

import allocations_rp_api_sdk as rp


def first_mapped_user(client):
    user = next((u for u in client.users.iter(limit=100) if u.rp_person_ids), None)
    if user is None:
        pytest.skip("the site has no user with a mapping to update")
    return user, client.users.maps.list(user.person_id, limit=1).data[0]


def test_me_reports_the_site_and_limits(client):
    site = client.me()
    assert site.site_name
    assert site.api_version
    assert "/v1/users" in site.pagination


def test_list_and_iter_agree(client):
    page = client.lookups.states.list(limit=5)
    assert len(page.data) <= 5
    assert page.pagination.offset == 0
    streamed = list(client.lookups.states.iter(limit=5))
    assert len(streamed) >= len(page.data)


def test_notification_queue_lists(client):
    page = client.notifications.modified_users.list(limit=5)
    assert page.pagination.returned == len(page.data)


def test_detail_read_update_and_stale_revision(client):
    user, mapping = first_mapped_user(client)
    args = (user.person_id, mapping.people_map_id)
    record = client.users.maps.get(*args)
    changed = f"{record.rp_person_id}-{rp.new_idempotency_key()[:8]}"
    try:
        updated = client.users.maps.update(*args, rp_person_id=changed, expected_revision=record)
        assert updated.rp_person_id == changed
        with pytest.raises(rp.RevisionConflictError):
            client.users.maps.update(*args, rp_person_id=record.rp_person_id, expected_revision=record)
    finally:
        fresh = client.users.maps.get(*args)
        client.users.maps.update(*args, rp_person_id=record.rp_person_id, expected_revision=fresh)


def test_idempotent_replay_returns_the_same_result(client):
    user, mapping = first_mapped_user(client)
    key = rp.new_idempotency_key()
    record = client.users.maps.get(user.person_id, mapping.people_map_id)
    args = (user.person_id, mapping.people_map_id)
    first = client.users.maps.update(
        *args, rp_person_id=record.rp_person_id, expected_revision=record, idempotency_key=key
    )
    again = client.users.maps.update(
        *args, rp_person_id=record.rp_person_id, expected_revision=record, idempotency_key=key
    )
    assert first.model_dump() == again.model_dump()
