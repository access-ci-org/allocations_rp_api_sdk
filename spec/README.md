# Vendored API spec

Everything here is a pinned snapshot of the service, the input to
`scripts/generate.py`. Refresh it deliberately, never at build time, then rerun
the generator and review the generated diff in the same commit.

| File | Source |
| --- | --- |
| `openapi.json` | service `docs/openapi.json` (the base spec; the generator's truth) |
| `openapi-sandbox.json` | spec of a sandbox-mode build; only the operations and schemas absent from `openapi.json` are used |
| `response-contract-examples.json` | service `docs/response-contract-examples.json`; parsed by the contract tests |

Refresh, from the service repo:

```sh
uv run python scripts/export_openapi.py
SDK=<path to this repository>
cp docs/openapi.json $SDK/spec/openapi.json
cp docs/response-contract-examples.json $SDK/spec/response-contract-examples.json
uv run python -c "import json; from main import create_app; print(json.dumps(create_app(sandbox=True).openapi(), indent=2))" > $SDK/spec/openapi-sandbox.json
```

Then `uv run python scripts/generate.py` here.

Snapshot taken from rp_api `5d8177b`; API `info.version` 0.1.0.
