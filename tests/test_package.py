import json
from pathlib import Path

import allocations_rp_api_sdk

SPEC = Path(__file__).resolve().parents[1] / "spec" / "openapi.json"


def test_targets_vendored_spec_version():
    assert json.loads(SPEC.read_text())["info"]["version"] == allocations_rp_api_sdk.API_VERSION
