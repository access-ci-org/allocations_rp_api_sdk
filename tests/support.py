import asyncio
import copy
import inspect
import json
from pathlib import Path

import httpx

import allocations_rp_api_sdk as rp
import generate

BASE = "https://rp.test"
SITE = "site-1"
KEY = "secret-key-123"

ROOT = Path(__file__).resolve().parents[1]
SPEC, _ = generate.load_spec()
SCHEMAS = SPEC["components"]["schemas"]
EXAMPLES = json.loads((ROOT / "spec" / "response-contract-examples.json").read_text())


class Harness:
    """Drives the sync and async clients through one interface."""

    def __init__(self, kind, router, **options):
        self.kind = kind
        self.router = router
        if kind == "sync":
            self.client = rp.Client(BASE, SITE, KEY, **options)
        else:
            self.client = rp.AsyncClient(BASE, SITE, KEY, **options)
        self.client._transport.sleep = self._sleep
        self.sleeps = []

    def _sleep(self, seconds):
        self.sleeps.append(seconds)
        if self.kind == "async":
            async def done():
                return None

            return done()
        return None

    def run(self, value):
        if inspect.isawaitable(value):
            return asyncio.run(self._await(value))
        return value

    @staticmethod
    async def _await(value):
        return await value

    def collect(self, iterator):
        if self.kind == "sync":
            return list(iterator)

        async def go():
            return [item async for item in iterator]

        return asyncio.run(go())

    def consume(self, iterator, handle):
        if self.kind == "sync":
            for item in iterator:
                handle(item)
            return

        async def go():
            async for item in iterator:
                handle(item)

        asyncio.run(go())

    def call(self, fn, *args, **kwargs):
        if self.kind == "sync":
            return fn(*args, **kwargs)
        return asyncio.run(self._await(fn(*args, **kwargs)))


def envelope(items, *, limit=None, offset=0, has_more=False, next_link=None, total=None):
    return {
        "data": items,
        "pagination": {
            "limit": limit,
            "offset": offset,
            "returned": len(items),
            "has_more": has_more,
            "total": total,
        },
        "links": {"next": next_link, "previous": None},
    }


def json_response(body, status=200, headers=None):
    return httpx.Response(status, json=body, headers=headers)


def deref(schema):
    while "$ref" in schema:
        schema = SCHEMAS[schema["$ref"].rsplit("/", 1)[-1]]
    for option in schema.get("anyOf", ()):
        if "$ref" in option:
            return deref(option)
    return schema


def synth(schema, depth=0):
    """A minimal valid value for a spec schema."""
    if "$ref" in schema:
        return synth(SCHEMAS[schema["$ref"].rsplit("/", 1)[-1]], depth)
    if "anyOf" in schema:
        options = [s for s in schema["anyOf"] if s.get("type") != "null"]
        return synth(options[0], depth) if options else None
    if "enum" in schema:
        return schema["enum"][0]
    if "const" in schema:
        return schema["const"]
    kind = schema.get("type")
    if kind == "string":
        return {"date": "2026-01-02", "date-time": "2026-01-02T03:04:05Z"}.get(schema.get("format"), "abc")
    if kind == "integer":
        return max(3, schema.get("minimum", 0))
    if kind == "number":
        return 1.5
    if kind == "boolean":
        return True
    if kind == "array":
        return [] if depth > 4 else [synth(schema.get("items", {}), depth + 1)]
    if kind == "object" or "properties" in schema:
        need = schema.get("required", ())
        return {k: synth(v, depth + 1) for k, v in schema.get("properties", {}).items() if k in need}
    return None


def operation(op_id):
    for path, item in SPEC["paths"].items():
        for method, raw in item.items():
            if method in generate.HTTP_METHODS and raw["operationId"] == op_id:
                return path, method, raw
    raise KeyError(op_id)


def sample(op_id):
    """The success status and a minimal valid body for an operation, from the spec."""
    _, _, raw = operation(op_id)
    code = next(c for c in raw["responses"] if c.startswith("2"))
    content = raw["responses"][code].get("content")
    if not content:
        return int(code), None
    schema = content["application/json"]["schema"]
    document = synth(schema)
    if "pagination" in deref(schema).get("properties", {}):
        document["pagination"] = envelope(document["data"], limit=5)["pagination"]
        document["links"] = {"next": None, "previous": None}
    return int(code), document


def reply(op_id):
    status, document = sample(op_id)
    return httpx.Response(status) if document is None else json_response(document, status)


def item_of(op_id, **fields):
    _, document = sample(op_id)
    item = copy.deepcopy(document["data"][0])
    item.update(fields)
    return item


def site_document(maxima=None):
    _, document = sample("get_me")
    document["data"]["pagination"] = {
        key: {"default": None, "maximum": value} for key, value in (maxima or {}).items()
    }
    return document
