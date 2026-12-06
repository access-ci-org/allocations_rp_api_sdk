import json
import pickle

import httpx
import pytest

import allocations_rp_api_sdk as rp
from allocations_rp_api_sdk import errors, models as m
from allocations_rp_api_sdk._version import DISTRIBUTION
from support import BASE, EXAMPLES, KEY, SITE, Harness, envelope, item_of, json_response, reply, site_document


def sent(route):
    return route.calls.last.request


def body_of(route):
    return json.loads(sent(route).content)


class TestRevisions:
    def test_revision_of_forms(self):
        record = m.UserMapResponse.model_validate(EXAMPLES["editable_detail"]["body"]["data"])
        assert rp.revision_of("r1-x") == "r1-x"
        with pytest.raises(TypeError):
            rp.revision_of(record)
        with pytest.raises(TypeError):
            rp.revision_of(7)
        carrier = rp.RPModel.model_validate({"write_revision": "r2-y"})
        assert rp.revision_of(carrier) == "r2-y"
        preview = rp.RPModel.model_validate({"write_revision": None, "source_revision": "r3-z"})
        assert rp.revision_of(preview) == "r3-z"

    def test_detail_read_feeds_the_next_write(self, harness, router):
        detail = EXAMPLES["editable_detail"]["body"]
        router.get("/v1/users/42/map/7").mock(return_value=json_response(detail))
        write = router.patch("/v1/users/42/map/7").mock(return_value=reply("update_user_map"))
        record = harness.call(harness.client.users.maps.get, 42, 7)
        assert rp.revision_of(record) == detail["meta"]["write_revision"]
        assert record.response.status_code == 200
        harness.call(harness.client.users.maps.update, 42, 7, rp_person_id="x", expected_revision=record)
        assert sent(write).headers["expected-revision"] == detail["meta"]["write_revision"]

    def test_expected_revision_is_required_on_patch_and_delete(self):
        client = rp.Client(BASE, SITE, KEY)
        with pytest.raises(TypeError):
            client.users.maps.update(1, 2, rp_person_id="x")
        with pytest.raises(TypeError):
            client.users.maps.delete(1, 2)

    def test_put_revision_is_optional(self, harness, router):
        route = router.put("/v1/resource_user_states").mock(return_value=reply("set_resource_user_state"))
        harness.call(harness.client.resource_user_states.set, resource_user_state="active", person_id=1)
        assert "expected-revision" not in sent(route).headers
        harness.call(
            harness.client.resource_user_states.set,
            resource_user_state="active",
            person_id=1,
            expected_revision="r9",
        )
        assert sent(route).headers["expected-revision"] == "r9"

    def test_create_keeps_location_and_delete_returns_none(self, harness, router):
        created = reply("create_user_map")
        created.headers["Location"] = "/v1/users/1/map/9"
        router.post("/v1/users/1/map").mock(return_value=created)
        router.delete("/v1/users/1/map/9").mock(return_value=httpx.Response(204))
        record = harness.call(harness.client.users.maps.create, 1, rp_person_id="a")
        assert record.response.status_code == 201
        assert record.response.headers["location"] == "/v1/users/1/map/9"
        assert harness.call(harness.client.users.maps.delete, 1, 9, expected_revision="r") is None


class TestBodies:
    def test_not_given_is_omitted_and_none_is_null(self, harness, router):
        route = router.patch("/v1/users/1").mock(return_value=reply("update_user"))
        harness.call(harness.client.users.update, 1, rp_state="blocked", expected_revision="r")
        assert body_of(route) == {"rp_state": "blocked"}
        harness.call(harness.client.users.update, 1, rp_state="blocked", reason=None, expected_revision="r")
        assert body_of(route) == {"rp_state": "blocked", "reason": None}

    def test_body_list_items_accept_models_and_dicts(self, harness, router):
        route = router.post("/v1/resource_user_states/sync").mock(return_value=reply("sync_resource_user_states"))
        items = [
            m.ResourceUserStateSyncItem(person_id=1, resource_user_state="active"),
            {"rp_person_id": "p", "resource_user_state": "blocked"},
        ]
        harness.call(harness.client.resource_user_states.sync, items=items, resource_name="r", dry_run=True)
        assert body_of(route) == {
            "resource_name": "r",
            "items": [
                {"person_id": 1, "resource_user_state": "active"},
                {"rp_person_id": "p", "resource_user_state": "blocked"},
            ],
        }
        assert dict(sent(route).url.params) == {"dry_run": "true"}


class TestLimits:
    def limit_of(self, route):
        return dict(sent(route).url.params).get("limit")

    def test_default_limit_rules(self, harness, router):
        route = router.get("/v1/users").mock(return_value=json_response(envelope([])))
        users = harness.client.users
        harness.call(users.list)
        assert self.limit_of(route) == "1000"
        harness.call(users.list, user_history=True)
        assert self.limit_of(route) == "500"
        harness.call(users.list, limit=2500)
        assert self.limit_of(route) == "2500"
        harness.call(users.list, limit=None)
        assert self.limit_of(route) is None

    def test_me_caps_the_default_only(self, harness, router):
        route = router.get("/v1/users").mock(return_value=json_response(envelope([])))
        router.route(method="GET", path="/v1/me").mock(return_value=json_response(site_document({"/v1/users": 200})))
        site = harness.call(harness.client.me)
        assert site.site_name
        harness.call(harness.client.users.list)
        assert self.limit_of(route) == "200"
        harness.call(harness.client.users.list, user_history=True, limit=None)
        assert self.limit_of(route) is None

    def test_me_is_only_on_the_client(self, harness):
        assert not hasattr(harness.client, "site")

    def test_first_default_limit_call_reads_me_once(self, harness, router):
        me = router.route(method="GET", path="/v1/me").mock(return_value=json_response(site_document({"/v1/users": 200})))
        route = router.get("/v1/users").mock(return_value=json_response(envelope([])))
        harness.call(harness.client.users.list)
        harness.call(harness.client.users.list)
        assert me.call_count == 1
        assert self.limit_of(route) == "200"

    def test_explicit_limit_never_reads_me(self, harness, router):
        me = router.route(method="GET", path="/v1/me").mock(return_value=json_response(site_document({"/v1/users": 200})))
        route = router.get("/v1/users").mock(return_value=json_response(envelope([])))
        harness.call(harness.client.users.list, limit=2500)
        assert me.call_count == 0
        assert self.limit_of(route) == "2500"


def two_state_pages(router):
    first = envelope([item_of("list_states", id=1)], limit=1, has_more=True, next_link="/v1/states?limit=1&offset=1")
    last = envelope([item_of("list_states", id=2)], limit=1, offset=1)

    def serve(request):
        return json_response(last if request.url.params.get("offset") == "1" else first)

    router.get("/v1/states").mock(side_effect=serve)


class TestPaging:
    def test_page_exposes_envelope_and_follows_next(self, harness, router):
        two_state_pages(router)
        page = harness.call(harness.client.lookups.states.list, limit=1)
        assert page.has_more and page.links.next and [s.id for s in page.data] == [1]
        assert page.response.status_code == 200
        second = harness.call(page.next_page)
        assert [s.id for s in second.data] == [2]
        assert harness.call(second.next_page) is None

    def test_iter_follows_links_to_the_end(self, harness, router):
        two_state_pages(router)
        found = harness.collect(harness.client.lookups.states.iter(limit=1))
        assert [s.id for s in found] == [1, 2]

    def test_refuses_links_off_the_service(self, harness, router):
        page = envelope([], has_more=True, next_link="https://evil.test/v1/states?offset=1")
        router.get("/v1/states").mock(return_value=json_response(page))
        with pytest.raises(rp.RPAPIError):
            harness.collect(harness.client.lookups.states.iter())

    @pytest.mark.parametrize("link", ["/../x/states", f"{BASE}/v1/../../x", "/v1/./states"])
    def test_refuses_links_with_dot_segments(self, harness, router, link):
        page = envelope([], has_more=True, next_link=link)
        route = router.get("/v1/states").mock(return_value=json_response(page))
        with pytest.raises(rp.RPAPIError, match="path segments"):
            harness.collect(harness.client.lookups.states.iter())
        assert route.call_count == 1


class FakeQueue:
    def __init__(self, ids):
        self.items = list(ids)
        self.offsets = []

    def __call__(self, request):
        params = request.url.params
        offset, limit = int(params.get("offset", 0)), int(params["limit"])
        self.offsets.append(offset)
        window = self.items[offset : offset + limit]
        rows = [item_of("list_unmapped_user_tasks", person_id=i) for i in window]
        more = offset + limit < len(self.items)
        return json_response(envelope(rows, limit=limit, offset=offset, has_more=more))


class TestDrain:
    def test_each_item_once_and_refused_items_do_not_loop(self, harness, router):
        queue = FakeQueue(range(1, 8))
        router.get("/v1/tasks/unmapped_users").mock(side_effect=queue)
        seen = []

        def handle(task):
            seen.append(task.person_id)
            if task.person_id != 3:
                queue.items.remove(task.person_id)

        harness.consume(harness.client.tasks.unmapped_users.drain(limit=2), handle)
        assert sorted(seen) == [1, 2, 3, 4, 5, 6, 7]
        assert len(seen) == len(set(seen))
        assert queue.items == [3]
        assert len(queue.offsets) < 12

    def test_untouched_queue_pages_through_once(self, harness, router):
        queue = FakeQueue(range(1, 6))
        router.get("/v1/tasks/unmapped_users").mock(side_effect=queue)
        got = harness.collect(harness.client.tasks.unmapped_users.drain(limit=2))
        assert [t.person_id for t in got] == [1, 2, 3, 4, 5]
        assert queue.offsets == [0, 0, 2, 2, 4, 4]

    def test_versioned_notifications_are_distinct_by_version(self, harness, router):
        rows = [
            item_of("list_modified_user_notifications", person_id=1, notification_version=1),
            item_of("list_modified_user_notifications", person_id=1, notification_version=2),
        ]
        router.get("/v1/notifications/modified_users").mock(return_value=json_response(envelope(rows, limit=5)))
        assert len(harness.collect(harness.client.notifications.modified_users.drain(limit=5))) == 2

    def test_empty_queue_ends_immediately(self, harness, router):
        route = router.get("/v1/tasks/unmapped_users").mock(return_value=json_response(envelope([], limit=5)))
        assert harness.collect(harness.client.tasks.unmapped_users.drain(limit=5)) == []
        assert route.call_count == 1


class TestAcknowledge:
    def test_record_supplies_id_and_version(self, harness, router):
        route = router.post("/v1/notifications/modified_users/5").mock(return_value=reply("acknowledge_modified_user_notification"))
        record = m.ModifiedUserNotification.model_validate(
            item_of("list_modified_user_notifications", person_id=5, notification_version=9)
        )
        harness.call(harness.client.notifications.modified_users.acknowledge, record)
        assert body_of(route) == {"notification_version": 9}

    def test_id_needs_a_version_where_required(self, harness, router):
        route = router.post("/v1/notifications/suspended_users/6").mock(return_value=reply("acknowledge_suspended_user_notification"))
        with pytest.raises(TypeError):
            harness.call(harness.client.notifications.suspended_users.acknowledge, 6)
        harness.call(harness.client.notifications.suspended_users.acknowledge, 6, notification_version=2)
        assert body_of(route) == {"notification_version": 2}

    def test_merged_users_send_no_body(self, harness, router):
        route = router.post("/v1/notifications/merged_users/8").mock(return_value=reply("acknowledge_merged_user_notification"))
        harness.call(harness.client.notifications.merged_users.acknowledge, 8)
        assert sent(route).content == b""
        record = m.MergedUserNotification.model_validate(
            item_of("list_merged_user_notifications", merged_user_id=9, notification_version=4)
        )
        route9 = router.post("/v1/notifications/merged_users/9").mock(return_value=reply("acknowledge_merged_user_notification"))
        harness.call(harness.client.notifications.merged_users.acknowledge, record)
        assert route9.called
        assert sent(route9).content == b""

    def test_merged_users_take_no_version(self, harness):
        with pytest.raises(TypeError):
            harness.call(harness.client.notifications.merged_users.acknowledge, 8, notification_version=1)

    def test_a_record_of_another_type_is_rejected(self, harness):
        user = m.UserResponse.model_validate(item_of("list_users"))
        with pytest.raises(TypeError):
            harness.call(harness.client.notifications.merged_users.acknowledge, user)


ERROR_STATUS = {
    "missing_credentials": 400, "bad_request": 400, "invalid_credentials": 401, "unauthorized": 401,
    "site_forbidden": 403, "key_read_only": 403, "not_found": 404, "method_not_allowed": 405, "duplicate_record": 409,
    "integrity_conflict": 409, "write_revision_conflict": 409, "idempotency_key_conflict": 409,
    "notification_version_conflict": 409, "validation_error": 422, "write_revision_required": 428,
    "rate_limited": 429, "internal_error": 500, "service_unavailable": 503,
    "write_busy": 503, "database_busy": 503,
}


class TestErrors:
    @pytest.mark.parametrize("code,status", sorted(ERROR_STATUS.items()))
    def test_every_documented_code_maps_to_its_class(self, make_harness, router, code, status):
        route = router.get("/v1/resources/1").mock(
            return_value=json_response(
                {"code": code, "message": "nope", "field_errors": [], "request_id": "req-1"}, status
            )
        )
        harness = make_harness(max_retries=0)
        with pytest.raises(errors.APIStatusError) as caught:
            harness.call(harness.client.resources.get, 1)
        error = caught.value
        assert type(error) is errors.CODE_CLASSES[code]
        assert (error.status, error.code, error.request_id) == (status, code, "req-1")
        assert route.called

    def test_a_read_only_keys_write_raises_an_error_older_code_already_catches(self, make_harness, router):
        route = router.post("/v1/users/7/map").mock(return_value=json_response(
            {"code": "key_read_only", "message": "This API key is read-only.", "field_errors": [],
             "request_id": "req-1"}, 403))
        harness = make_harness(max_retries=3)
        with pytest.raises(errors.PermissionDeniedError) as caught:
            harness.call(harness.client.users.maps.create, 7, rp_person_id="rp-7")
        assert type(caught.value) is errors.ReadOnlyKeyError and caught.value.code == "key_read_only"
        assert route.call_count == 1  # a refusal is never retried

    def test_account_declined_and_unknown_codes_fall_back_to_status(self, make_harness, router):
        harness = make_harness(max_retries=0)
        for code, status, cls in [
            ("account_declined", 409, errors.ConflictError),
            ("brand_new", 404, errors.NotFoundError),
            ("brand_new", 502, errors.ServerError),
            ("brand_new", 418, errors.APIStatusError),
        ]:
            router.get("/v1/resources/1").mock(return_value=json_response({"code": code, "message": "x"}, status))
            with pytest.raises(cls) as caught:
                harness.call(harness.client.resources.get, 1)
            assert type(caught.value) is cls

    def test_field_errors_and_conflict_subclasses(self, harness, router):
        body = EXAMPLES["validation_error"]["body"]
        router.get("/v1/resources/1").mock(return_value=json_response(body, 422))
        with pytest.raises(errors.UnprocessableEntityError) as caught:
            harness.call(harness.client.resources.get, 1)
        assert caught.value.field_errors and caught.value.field_errors[0].location
        assert isinstance(errors.RevisionConflictError(status=409), errors.ConflictError)

    def test_non_json_error_body(self, make_harness, router):
        router.get("/v1/resources/1").mock(return_value=httpx.Response(502, text="bad gateway"))
        harness = make_harness(max_retries=0)
        with pytest.raises(errors.ServerError) as caught:
            harness.call(harness.client.resources.get, 1)
        assert "bad gateway" in str(caught.value)

    def test_key_never_appears_in_repr_or_errors(self, make_harness, router):
        router.get("/v1/resources/1").mock(
            return_value=json_response({"code": "invalid_credentials", "message": f"bad key {KEY}"}, 401)
        )
        harness = make_harness(max_retries=0)
        with pytest.raises(errors.AuthenticationError) as caught:
            harness.call(harness.client.resources.get, 1)
        assert KEY not in str(caught.value) and KEY not in repr(caught.value)
        assert KEY not in repr(harness.client) and KEY not in repr(harness.client.settings)

    def test_key_is_masked_on_every_kept_request(self, make_harness, router):
        router.get("/v1/resources/1").mock(return_value=reply("get_resource"))
        router.get("/v1/resources/2").mock(return_value=json_response({"code": "not_found", "message": "x"}, 404))
        router.get("/v1/resources/3").mock(side_effect=httpx.ConnectError("down"))
        router.get("/v1/users").mock(return_value=json_response(envelope([])))
        harness = make_harness(max_retries=0)
        kept = [harness.call(harness.client.resources.get, 1).response.request]
        kept.append(harness.call(harness.client.users.list).response.request)
        with pytest.raises(errors.NotFoundError) as missing:
            harness.call(harness.client.resources.get, 2)
        kept.append(missing.value.response.request)
        with pytest.raises(errors.TransportError) as down:
            harness.call(harness.client.resources.get, 3)
        kept.append(down.value.__cause__.request)
        for request in kept:
            assert request.headers["XA-API-KEY"] == "***"
            assert KEY not in repr(request.headers)

    def test_a_string_field_location_is_one_step(self, harness, router):
        body = {"code": "bad_request", "message": "x", "field_errors": [{"location": "header", "code": "c", "message": "m"}]}
        router.get("/v1/resources/1").mock(return_value=json_response(body, 400))
        with pytest.raises(errors.BadRequestError) as caught:
            harness.call(harness.client.resources.get, 1)
        assert caught.value.field_errors[0].location == ["header"]

    def test_url_credentials_are_stripped(self):
        error = errors.APIStatusError(status=500, method="GET", url="https://user:pw@host.test/v1/x?a=1")
        assert "pw" not in str(error) and "user" not in str(error)


class TestRetries:
    def test_get_retries_503_and_honours_retry_after(self, make_harness, router):
        route = router.get("/v1/resources/1").mock(
            side_effect=[httpx.Response(503, headers={"Retry-After": "3"}), reply("get_resource")]
        )
        harness = make_harness()
        harness.call(harness.client.resources.get, 1)
        assert route.call_count == 2 and harness.sleeps == [3.0]

    def test_429_is_retried_then_raised_when_exhausted(self, make_harness, router):
        route = router.get("/v1/resources/1").mock(return_value=httpx.Response(429, json={"code": "rate_limited"}))
        harness = make_harness(max_retries=2)
        with pytest.raises(errors.RateLimitedError):
            harness.call(harness.client.resources.get, 1)
        assert route.call_count == 3 and len(harness.sleeps) == 2

    @pytest.mark.parametrize("asked", ["31", "inf", "1e999"])
    def test_a_retry_after_beyond_the_backoff_cap_is_raised_not_slept(self, make_harness, router, asked):
        route = router.get("/v1/resources/1").mock(
            return_value=httpx.Response(429, json={"code": "rate_limited"}, headers={"Retry-After": asked})
        )
        harness = make_harness()
        with pytest.raises(errors.RateLimitedError):
            harness.call(harness.client.resources.get, 1)
        assert route.call_count == 1 and harness.sleeps == []

    @pytest.mark.parametrize("status", [409, 428, 500])
    def test_never_retried_statuses(self, make_harness, router, status):
        route = router.get("/v1/resources/1").mock(return_value=httpx.Response(status, json={"code": "x"}))
        harness = make_harness()
        with pytest.raises(errors.APIStatusError):
            harness.call(harness.client.resources.get, 1)
        assert route.call_count == 1

    @pytest.mark.parametrize("code", ["service_unavailable", "database_busy"])
    def test_writes_without_a_key_are_not_retried(self, make_harness, router, code):
        route = router.post("/v1/users/1/map").mock(return_value=httpx.Response(503, json={"code": code}))
        harness = make_harness()
        with pytest.raises(errors.ServerError):
            harness.call(harness.client.users.maps.create, 1, rp_person_id="a")
        assert route.call_count == 1

    @pytest.mark.parametrize("refusal,slept", [
        (httpx.Response(429, json={"code": "rate_limited"}, headers={"Retry-After": "1"}), 1.0),
        (httpx.Response(503, json={"code": "write_busy"}, headers={"Retry-After": "30"}), 30.0),
    ])
    def test_a_write_the_service_refused_untouched_is_retried_without_a_key(self, make_harness, router, refusal, slept):
        route = router.post("/v1/users/1/map").mock(side_effect=[refusal, reply("create_user_map")])
        harness = make_harness()
        harness.call(harness.client.users.maps.create, 1, rp_person_id="a")
        assert route.call_count == 2 and harness.sleeps == [slept]
        assert "idempotency-key" not in route.calls[1].request.headers

    @pytest.mark.parametrize("body", [b"<html>busy</html>", b'["write_busy"]', b'{"code": 503}'])
    def test_an_unreadable_503_is_not_taken_for_a_refusal(self, make_harness, router, body):
        route = router.post("/v1/users/1/map").mock(return_value=httpx.Response(503, content=body))
        harness = make_harness()
        with pytest.raises(errors.ServerError):
            harness.call(harness.client.users.maps.create, 1, rp_person_id="a")
        assert route.call_count == 1

    def test_writes_with_a_key_are_retried(self, make_harness, router):
        route = router.post("/v1/users/1/map").mock(
            side_effect=[httpx.Response(503, json={"code": "service_unavailable"}), reply("create_user_map")]
        )
        harness = make_harness()
        harness.call(harness.client.users.maps.create, 1, rp_person_id="a", idempotency_key="k")
        assert route.call_count == 2
        assert route.calls[0].request.headers["idempotency-key"] == "k"
        assert route.calls[1].request.headers["idempotency-key"] == "k"

    def test_a_request_that_cannot_be_sent_is_not_retried(self, make_harness, router):
        route = router.get("/v1/resources/1").mock(side_effect=httpx.LocalProtocolError("Illegal header value b'x'"))
        harness = make_harness()
        with pytest.raises(errors.TransportError, match="could not be sent") as caught:
            harness.call(harness.client.resources.get, 1)
        assert route.call_count == 1 and "Illegal header" not in str(caught.value)

    def test_an_undecodable_body_is_a_transport_error_and_not_retried(self, make_harness, router):
        route = router.get("/v1/resources/1").mock(side_effect=httpx.DecodingError("bad gzip"))
        harness = make_harness()
        with pytest.raises(errors.TransportError):
            harness.call(harness.client.resources.get, 1)
        assert route.call_count == 1

    def test_connection_errors_retry_gets_only(self, make_harness, router):
        get = router.get("/v1/resources/1").mock(side_effect=httpx.ConnectError("down"))
        patch = router.patch("/v1/users/1").mock(side_effect=httpx.ConnectError("down"))
        harness = make_harness()
        with pytest.raises(errors.TransportError):
            harness.call(harness.client.resources.get, 1)
        assert get.call_count == 3
        with pytest.raises(errors.TransportError):
            harness.call(harness.client.users.update, 1, rp_state="normal", expected_revision="r")
        assert patch.call_count == 1

    def test_a_stream_cut_mid_body_is_retried_when_replay_safe(self, make_harness, router):
        route = router.get("/v1/resources/1").mock(
            side_effect=[httpx.RemoteProtocolError("peer closed connection"), reply("get_resource")]
        )
        harness = make_harness()
        assert harness.call(harness.client.resources.get, 1).response.status_code == 200
        assert route.call_count == 2

    def test_a_cut_stream_that_keeps_failing_is_incomplete(self, make_harness, router):
        route = router.get("/v1/resources/1").mock(side_effect=httpx.RemoteProtocolError("peer closed connection"))
        harness = make_harness()
        with pytest.raises(errors.IncompleteResponseError):
            harness.call(harness.client.resources.get, 1)
        assert route.call_count == 3

    def test_a_failed_write_without_a_key_says_it_may_have_been_applied(self, make_harness, router):
        router.patch("/v1/users/1").mock(side_effect=httpx.ConnectError("down"))
        router.get("/v1/resources/1").mock(side_effect=httpx.ConnectError("down"))
        harness = make_harness(max_retries=0)
        with pytest.raises(errors.TransportError) as write:
            harness.call(harness.client.users.update, 1, rp_state="normal", expected_revision="r")
        assert "may have been applied" in str(write.value)
        with pytest.raises(errors.TransportError) as read:
            harness.call(harness.client.resources.get, 1)
        assert "retry the request" in str(read.value)

    def test_new_idempotency_key_is_unique(self):
        assert rp.new_idempotency_key() != rp.new_idempotency_key()


class TestArgumentChecks:
    @pytest.mark.parametrize("key", ["", "   ", "x" * 201, "caf\u00e9", "a\nb", " lead", "trail "])
    def test_an_invalid_idempotency_key_is_refused_before_sending(self, harness, router, key):
        route = router.post("/v1/users/1/map").mock(return_value=reply("create_user_map"))
        with pytest.raises(ValueError, match="idempotency_key"):
            harness.call(harness.client.users.maps.create, 1, rp_person_id="a", idempotency_key=key)
        assert not route.called

    def test_a_non_string_idempotency_key_is_refused(self, harness, router):
        with pytest.raises(TypeError, match="idempotency_key"):
            harness.call(harness.client.users.maps.create, 1, rp_person_id="a", idempotency_key=123)

    @pytest.mark.parametrize("key", ["x" * 200, "job 42:step 1"])
    def test_a_valid_idempotency_key_is_sent(self, harness, router, key):
        route = router.post("/v1/users/1/map").mock(return_value=reply("create_user_map"))
        harness.call(harness.client.users.maps.create, 1, rp_person_id="a", idempotency_key=key)
        assert sent(route).headers["idempotency-key"] == key

    @pytest.mark.parametrize("value", ["", ".", ".."])
    def test_dot_segments_and_empty_path_arguments_are_refused(self, harness, router, value):
        with pytest.raises(ValueError, match="person_id"):
            harness.call(harness.client.users.maps.get, value, 1)
        assert not router.calls

    def test_other_path_arguments_are_encoded(self, harness, router):
        route = router.get(url__regex=r"/v1/users/a%2F\.\./map/1$").mock(return_value=reply("get_user_map"))
        harness.call(harness.client.users.maps.get, "a/..", 1)
        assert route.called


class TestRedirects:
    def test_a_redirect_is_never_followed_even_by_a_following_http_client(self, kind, router):
        route = router.get("/v1/resources/1").mock(
            return_value=httpx.Response(302, headers={"Location": "https://elsewhere.test/steal"})
        )
        elsewhere = router.get(url="https://elsewhere.test/steal").mock(return_value=httpx.Response(200, json={}))
        http = (httpx.Client if kind == "sync" else httpx.AsyncClient)(follow_redirects=True)
        client = (rp.Client if kind == "sync" else rp.AsyncClient)(BASE, SITE, KEY, http_client=http, max_retries=0)
        with pytest.raises(errors.APIStatusError):
            Harness(kind, router).call(client.resources.get, 1)
        assert route.call_count == 1 and not elsewhere.called


class TestIncompleteResponses:
    def test_truncated_json(self, harness, router):
        router.get("/v1/users").mock(return_value=httpx.Response(200, content=b'{"data": [{"person_id": 1'))
        with pytest.raises(errors.IncompleteResponseError):
            harness.call(harness.client.users.list)

    def test_collection_without_pagination(self, harness, router):
        router.get("/v1/users").mock(return_value=json_response({"data": []}))
        with pytest.raises(errors.IncompleteResponseError):
            harness.call(harness.client.users.list)

    def test_cut_connection_is_incomplete(self, make_harness, router):
        router.get("/v1/users").mock(side_effect=httpx.RemoteProtocolError("peer closed connection"))
        harness = make_harness(max_retries=0)
        with pytest.raises(errors.IncompleteResponseError):
            harness.call(harness.client.users.list)

    def test_incomplete_is_a_transport_error(self):
        assert issubclass(errors.IncompleteResponseError, errors.TransportError)

    def test_unexpected_shape_is_a_validation_error(self, harness, router):
        router.get("/v1/resources/1").mock(return_value=json_response({"data": {"unrelated": 1}}))
        with pytest.raises(errors.ResponseValidationError):
            harness.call(harness.client.resources.get, 1)


class TestConfiguration:
    def test_environment_fallback_and_url_normalisation(self, monkeypatch):
        monkeypatch.setenv("RP_API_URL", "https://rp.test/v1/")
        monkeypatch.setenv("RP_API_SITE", "s")
        monkeypatch.setenv("RP_API_KEY", "k")
        client = rp.Client()
        assert client.settings.base_url == "https://rp.test" and client.settings.site == "s"

    @pytest.mark.parametrize(
        "url",
        [
            "http://rp.example.org",
            "rp.example.org",
            "ftp://rp.example.org",
            "https://",
            "https://user:pw@rp.example.org",
            "https://rp.example.org?x=1",
            "https://rp.example.org#top",
            "https://rp.example.org:abc",
        ],
    )
    def test_an_unsafe_or_malformed_base_url_fails_at_construction(self, url):
        with pytest.raises(errors.ConfigurationError, match="base_url"):
            rp.Client(url, SITE, KEY)

    @pytest.mark.parametrize("url", ["http://localhost:8000", "http://127.0.0.1:8765/v1", "http://[::1]:8000"])
    def test_plain_http_is_allowed_for_loopback(self, url):
        assert rp.Client(url, SITE, KEY).settings.base_url.startswith("http://")

    @pytest.mark.parametrize(
        "site, key", [(SITE, KEY + "\n"), (SITE, " " + KEY), (SITE, "a b"), (SITE + "\n", KEY), (SITE, "k\u00e9y")]
    )
    def test_a_site_or_key_with_whitespace_fails_without_echoing_it(self, site, key):
        with pytest.raises(errors.ConfigurationError) as caught:
            rp.Client(BASE, site, key)
        assert KEY not in str(caught.value) and "k\u00e9y" not in str(caught.value)

    def test_missing_settings_fail_at_construction(self, monkeypatch):
        for name in ("RP_API_URL", "RP_API_SITE", "RP_API_KEY"):
            monkeypatch.delenv(name, raising=False)
        with pytest.raises(errors.ConfigurationError) as caught:
            rp.Client()
        assert "RP_API_KEY" in str(caught.value)

    def test_user_agent_and_context_manager(self, router):
        route = router.get("/v1/resources/1").mock(return_value=reply("get_resource"))
        with rp.Client(BASE, SITE, KEY) as client:
            client.resources.get(1)
        assert sent(route).headers["user-agent"] == f"{DISTRIBUTION}/{rp.__version__} (api {rp.API_VERSION})"

    def test_caller_supplied_http_client_is_not_closed(self, router):
        http = httpx.Client()
        rp.Client(BASE, SITE, KEY, http_client=http).close()
        assert not http.is_closed
        http.close()


class TestRecordIdentity:
    def fetch(self, harness, router, body):
        router.get("/v1/users/42/map/7").mock(return_value=json_response(body))
        return harness.call(harness.client.users.maps.get, 42, 7)

    def test_records_with_equal_data_are_equal(self, harness, router):
        detail = EXAMPLES["editable_detail"]["body"]
        first = self.fetch(harness, router, detail)
        second = self.fetch(harness, router, detail)
        assert first.response is not second.response
        assert first == second
        assert first != second.model_copy(update={"rp_person_id": "other"})

    def test_pickle_drops_the_response_but_keeps_the_revision(self, harness, router):
        detail = EXAMPLES["editable_detail"]["body"]
        record = self.fetch(harness, router, detail)
        data = pickle.dumps(record)
        assert KEY.encode() not in data
        restored = pickle.loads(data)
        assert restored == record
        assert restored.response is None
        assert rp.revision_of(restored) == detail["meta"]["write_revision"]


class TestErrorIdentity:
    def test_status_errors_survive_pickle_without_the_response(self, harness, router):
        router.get("/v1/resources/1").mock(
            return_value=json_response(EXAMPLES["validation_error"]["body"], 422)
        )
        with pytest.raises(errors.UnprocessableEntityError) as caught:
            harness.call(harness.client.resources.get, 1)
        original = caught.value
        assert original.response is not None
        data = pickle.dumps(original)
        assert KEY.encode() not in data
        restored = pickle.loads(data)
        assert type(restored) is type(original)
        assert str(restored) == str(original)
        assert (restored.status, restored.code, restored.request_id) == (
            original.status,
            original.code,
            original.request_id,
        )
        assert restored.field_errors == original.field_errors
        assert restored.response is None


class TestIncompleteAdvice:
    def test_only_replay_safe_requests_are_told_to_retry(self, harness, router):
        cut = httpx.Response(200, content=b'{"data": [')
        router.get("/v1/users").mock(return_value=cut)
        router.post("/v1/users/1/map").mock(return_value=cut)
        with pytest.raises(errors.IncompleteResponseError, match="retry the request"):
            harness.call(harness.client.users.list)
        with pytest.raises(errors.IncompleteResponseError, match="may have been applied"):
            harness.call(harness.client.users.maps.create, 1, rp_person_id="a")
        with pytest.raises(errors.IncompleteResponseError, match="retry the request"):
            harness.call(harness.client.users.maps.create, 1, rp_person_id="a", idempotency_key="k")

