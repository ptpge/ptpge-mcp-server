"""0.47.0 (SD-0119) — what a print shop accepts follows from what it has.
The vectors are the reference implementation's (tools/coverage.py --mint); this copy of the rule must answer alike."""
import json
import pathlib

from ptpge_mcp import check
from ptpge_mcp.coverage import beyond, covered

ROOT = pathlib.Path(__file__).resolve().parents[2]
PACK = json.loads((ROOT / "tests/fixtures/coverage-vectors.json").read_text("utf-8"))


def test_every_vector_is_answered_as_the_reference_answers_it():
    for v in PACK["vectors"]:
        res = covered(v["declaration"], v["templates"])
        assert res == v["expect"] if "beyond" not in v["expect"] else {k: x for k, x in v["expect"].items() if k != "beyond"}, v["id"]
        if "beyond" in v["expect"]:
            assert beyond(v["declaration"], v["templates"]) == v["expect"]["beyond"], v["id"]


def test_the_rule_is_the_same_text_as_the_reference():
    cut = lambda s: s[s.index("# ---- the rule (keep this block identical"):s.index("# ---- end of the rule")]  # noqa: E731
    assert cut((ROOT / "tools/coverage.py").read_text("utf-8")) == cut((ROOT / "mcp-server/ptpge_mcp/coverage.py").read_text("utf-8"))


class _Cache:
    """The product templates of the repository, as the vocabulary cache serves them."""
    def __init__(self):
        self.t = {}
        for f in (ROOT / "terms/ordering/products").glob("*.jsonld"):
            d = json.loads(f.read_text("utf-8")); self.t[d["id"]] = d
    def all_terms(self): return dict(self.t)
    def get_term(self, u): return self.t.get(u if str(u).startswith("https://") else "https://ptpge.org/v1/" + str(u).lstrip("/"))


def test_a_statement_beyond_the_capability_is_named_in_a_warning():
    v = next(x for x in PACK["vectors"] if x["id"] == "stated-beyond-the-capability")
    warnings = []
    out = check._check_coverage(v["declaration"], _Cache(), warnings)
    assert out["stated"] == 2 and out["follows"] == 1 and list(out["notCovered"]) == ["stickers"]
    assert warnings == ["acceptsRequestsFor[0]: stickers does not follow from the capability — needs one of: kiss-cutting, die-cutting, laser-cutting"]


def test_a_consistent_declaration_gets_no_warning_and_no_list_means_no_check():
    v = next(x for x in PACK["vectors"] if x["id"] == "sheet-shop-without-cutting")
    d = dict(v["declaration"], acceptsRequestsFor=["https://ptpge.org/v1/ordering/products/brochures", "https://ptpge.org/v1/ordering/products/booklets"])
    w = []
    assert check._check_coverage(d, _Cache(), w)["follows"] == 2 and w == []
    assert check._check_coverage(v["declaration"], _Cache(), w) is None       # nothing stated, nothing to recompute
    assert check._check_coverage(d, None, w) is None                           # no vocabulary on hand: say nothing
