"""Interoperability checks against the upstream RFC 8785 JSON test corpus."""
import json
from pathlib import Path

import pytest

from dvbaros.services.dataset_manifest import _canonical_value

FIXTURE_ROOT = Path(__file__).parent / "fixtures" / "rfc8785"
VECTOR_NAMES = (
    "arrays.json",
    "french.json",
    "structures.json",
    "unicode.json",
    "values.json",
    "weird.json",
)


@pytest.mark.parametrize("name", VECTOR_NAMES)
def test_canonicalizer_matches_upstream_rfc8785_vector(name: str) -> None:
    source = json.loads((FIXTURE_ROOT / "input" / name).read_text(encoding="utf-8"))
    expected = (FIXTURE_ROOT / "output" / name).read_text(encoding="utf-8").rstrip("\n")
    assert _canonical_value(source) == expected
