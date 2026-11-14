"""The public ptpge-cfs/1 test vectors (tests/vectors/ptpge-cfs1-test-vectors.json).

Any implementation of ptpge-cfs/1 should reproduce every vector and refuse every
refusal. The file is generated in the specification's own repository from the
reference implementation and cross-checked against this server and the Engine.
"""
import hashlib
import json
import pathlib

import pytest

from ptpge_mcp import fingerprint as fp

DATA = json.loads((pathlib.Path(__file__).parent / "vectors" / "ptpge-cfs1-test-vectors.json").read_text("utf-8"))


@pytest.mark.parametrize("v", DATA["vectors"], ids=lambda v: v["id"])
def test_vector(v):
    canonical = fp.canonical_string(v["input"], v["profile"])
    assert canonical == v["canonical"]
    assert hashlib.sha256(canonical.encode("utf-8")).hexdigest() == v["sha256"]
    assert fp.fingerprint(v["input"], v["profile"]) == v["sha256"]


@pytest.mark.parametrize("r", DATA["refusals"], ids=lambda r: r["id"])
def test_refusal(r):
    with pytest.raises(ValueError):
        fp.canonical_string(r["input"], r["profile"])


def test_fingerprint_tool_gives_a_register_link_for_the_spec_only():
    """0.42.3 — only the spec profile is published in the public register (SD-0108)."""
    from ptpge_mcp import server as srv
    src = pathlib.Path(srv.__file__).read_text("utf-8")
    assert 'entry["resolverUrl"] = "https://ptpge.org/f/" + h' in src
    assert '"resolverUrl": "https://ptpge.org/f/" + h}' not in src
