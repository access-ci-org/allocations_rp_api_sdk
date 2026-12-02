import dataclasses
from pathlib import Path

import pytest

import generate

ROOT = Path(__file__).resolve().parents[1]


def test_committed_outputs_match_a_fresh_generation():
    stale = [rel for rel, text in generate.outputs().items() if (ROOT / rel).read_text() != text]
    assert not stale, f"run `uv run python scripts/generate.py` and commit: {stale}"


def test_every_spec_operation_is_mapped_once():
    spec, sandbox = generate.load_spec()
    generate.check_surface(spec, generate.extract(spec, sandbox))


@pytest.mark.parametrize("name", ["ops", "m", "NOT_GIVEN", "Page"])
def test_a_parameter_shadowing_a_generated_global_is_refused(name):
    spec, sandbox = generate.load_spec()
    ops = generate.extract(spec, sandbox)
    first = ops[0]
    ops[0] = dataclasses.replace(first, query=[*first.query, generate.Param(name, {"type": "string"}, False)])
    with pytest.raises(generate.SurfaceError, match="shadows"):
        generate.check_surface(spec, ops)
