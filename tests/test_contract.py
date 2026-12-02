import httpx
import pytest

import allocations_rp_api_sdk as rp
from allocations_rp_api_sdk import errors
from allocations_rp_api_sdk._paging import Page
from allocations_rp_api_sdk._transport import parse_response
from allocations_rp_api_sdk._operations import OPERATIONS as BY_ID
from support import EXAMPLES

SUCCESS_OPERATIONS = {
    "populated_list": "list_user_maps",
    "empty_list": "list_user_maps",
    "empty_list_with_total": "list_user_maps",
    "beyond_last_page": "list_user_maps",
    "detail": "get_project",
    "lookup": "list_states",
    "task_queue": "list_unmapped_user_tasks",
    "task_summary": "list_todo_tasks",
    "notification_acknowledgement": "acknowledge_modified_user_notification",
    "write_result": "update_user_map",
    "editable_detail": "get_user_map",
}

ERROR_CLASSES = {
    "validation_error": errors.UnprocessableEntityError,
    "conflict_error": errors.NotificationVersionConflictError,
    "missing_write_revision": errors.RevisionRequiredError,
    "stale_write_revision": errors.RevisionConflictError,
    "idempotency_key_conflict": errors.IdempotencyKeyConflictError,
}


def response(example):
    request = httpx.Request(example["method"], "https://rp.test" + example["path"])
    return httpx.Response(example["status"], json=example["body"], request=request)


def test_every_example_is_covered():
    assert set(EXAMPLES) == set(SUCCESS_OPERATIONS) | set(ERROR_CLASSES)


@pytest.mark.parametrize("name,op_id", sorted(SUCCESS_OPERATIONS.items()))
def test_success_examples_parse_with_the_generated_models(name, op_id):
    op = BY_ID[op_id]
    result = parse_response(op, response(EXAMPLES[name]), page=lambda *a: Page(*a, fetch=None))
    body = EXAMPLES[name]["body"]
    if "pagination" in body:
        assert len(result.data) == len(body["data"])
        assert result.pagination.total == body["pagination"].get("total")
    else:
        assert result.response.status_code == 200
    if "meta" in body:
        assert rp.revision_of(result) == body["meta"]["write_revision"]


@pytest.mark.parametrize("name,cls", sorted(ERROR_CLASSES.items()))
def test_error_examples_map_to_their_classes(name, cls):
    error = errors.error_from_response(response(EXAMPLES[name]))
    assert type(error) is cls
    assert error.request_id == EXAMPLES[name]["body"]["request_id"]
