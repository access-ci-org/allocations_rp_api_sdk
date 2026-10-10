# Vendored API spec

`openapi.json` is a pinned snapshot of the service's spec, the input to model
generation. Refresh it deliberately, never at build time:

```sh
# in the rp_api service repo
uv run python scripts/export_openapi.py
cp docs/openapi.json ../sdk/spec/openapi.json
```

Snapshot taken from rp_api `8b56977` plus the uncommitted Phase 0 spec
changes (operationIds, envelope names, trimmed errors); API `info.version` 0.1.0.
Record the source commit here each time it is refreshed, regenerate the
models, and review the generated diff in the same commit.
