"""One test per spec operation, for both clients, built from the spec itself."""

import json

import pytest

import generate
from allocations_rp_api_sdk import AsyncPage, Page
from allocations_rp_api_sdk._version import DISTRIBUTION
from support import KEY, SITE, SPEC, deref, json_response, reply, sample, synth

HTTP = generate.HTTP_METHODS
REVISION = "rev-abc"


def expected_pairs(name, value):
    values = value if isinstance(value, list) else [value]
    return [(name, "true" if v is True else "false" if v is False else str(v)) for v in values]


class Case:
    """What the spec says about one operation; the generator only names the method."""

    def __init__(self, path, method, raw):
        self.path, self.method, self.raw = path, method.upper(), raw
        self.id = raw["operationId"]
        params = raw.get("parameters", [])
        self.path_params = [p for p in params if p["in"] == "path"]
        self.query = {p["name"]: synth(p["schema"]) for p in params if p["in"] == "query"}
        if "limit" in self.query:
            self.query["limit"] = 5
        headers = {p["name"] for p in params if p["in"] == "header"}
        self.revision = "Expected-Revision" in headers
        self.idempotent = "Idempotency-Key" in headers
        request = raw.get("requestBody")
        self.body = None
        if request:
            properties = deref(request["content"]["application/json"]["schema"]).get("properties", {})
            self.body = {name: synth(schema) for name, schema in properties.items()}
        code, self.document = sample(self.id)
        self.code = str(code)
        self.collection = bool(self.document) and "pagination" in self.document
        self.path_values = [synth(p["schema"]) for p in self.path_params]
        self.url = path
        for param, value in zip(self.path_params, self.path_values):
            self.url = self.url.replace("{" + param["name"] + "}", str(value))


def cases():
    for path, item in SPEC["paths"].items():
        for method, raw in item.items():
            if method in HTTP:
                yield Case(path, method, raw)


CASES = list(cases())
ENTRIES = generate.SURFACE


def resolve(client, dotted):
    target = client
    for part in filter(None, dotted.split(".")):
        target = getattr(target, part)
    return target


def method_for(client, case):
    entry = ENTRIES[case.id]
    if entry.role == "ack":
        return resolve(client, ".".join(entry.ns + ("acknowledge",)))
    return resolve(client, ".".join(entry.ns + (entry.primary,)))


@pytest.mark.parametrize("case", CASES, ids=[c.id for c in CASES])
def test_operation(case, harness, router):
    entry = ENTRIES[case.id]
    route = router.route(method=case.method, path=case.url).mock(return_value=reply(case.id))

    method = method_for(harness.client, case)
    if entry.role == "ack":
        versioned = {"notification_version": 3} if case.body is not None else {}
        result = harness.call(method, case.path_values[0], **versioned)
        sent_body = versioned or None
    else:
        kwargs = dict(case.query)
        kwargs.update(case.body or {})
        if case.revision:
            kwargs["expected_revision"] = REVISION
        if case.idempotent:
            kwargs["idempotency_key"] = "key-1"
        result = harness.call(method, *case.path_values, **kwargs)
        sent_body = case.body

    request = route.calls.last.request
    assert request.method == case.method
    assert request.url.path == case.url
    assert request.headers["xa-site"] == SITE
    assert request.headers["xa-api-key"] == KEY
    assert request.headers["user-agent"].startswith(f"{DISTRIBUTION}/")
    if entry.role != "ack":
        want = [pair for name, value in case.query.items() for pair in expected_pairs(name, value)]
        assert sorted(request.url.params.multi_items()) == sorted(want)
    sends_revision = case.revision and entry.role != "ack"
    assert ("expected-revision" in request.headers) == sends_revision
    if sends_revision:
        assert request.headers["expected-revision"] == REVISION
    assert ("idempotency-key" in request.headers) == (case.idempotent and entry.role != "ack")
    if sent_body is None:
        assert request.content == b""
    else:
        assert json.loads(request.content) == sent_body

    if case.document is None:
        assert result is None
    elif case.collection:
        assert isinstance(result, (Page, AsyncPage))
        assert len(result.data) == 1
    else:
        assert result.response.status_code == int(case.code)


@pytest.mark.parametrize(
    "case", [c for c in CASES if ENTRIES[c.id].role in ("list", "queue")], ids=lambda c: c.id
)
def test_collection_iter_and_drain(case, harness, router):
    router.route(method="GET", path=case.url).mock(return_value=json_response(case.document))
    entry = ENTRIES[case.id]
    ns = resolve(harness.client, ".".join(entry.ns))
    assert len(harness.collect(ns.iter(*case.path_values))) == 1
    if entry.role == "queue":
        assert len(harness.collect(ns.drain(*case.path_values))) == 1
