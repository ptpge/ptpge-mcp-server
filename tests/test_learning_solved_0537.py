"""0.53.7: «Solved» takes a phrase off the learning list for good — it is not set aside, and it returns from zero."""
from ptpge_mcp import learning
from ptpge_mcp.learningpage import page_html


def test_solved_removes_the_row_and_it_returns_from_zero(tmp_path):
    learning.configure(str(tmp_path / "learning.json"))
    try:
        for _ in range(3):
            learning.record_search("matte lamination full", [])
        learning.record_search("handbags", [])
        learning.flush()
        assert {r["key"]: r["n"] for r in learning.snapshot()["misses"]} == {"matte lamination full": 3, "handbags": 1}
        assert learning.solve("matte lamination full") is True
        snap = learning.snapshot()
        assert [r["key"] for r in snap["misses"]] == ["handbags"]
        assert not snap.get("ignored")                      # solved is not «out of scope»
        learning.record_search("matte lamination full", [])
        learning.flush()
        assert {r["key"]: r["n"] for r in learning.snapshot()["misses"]}["matte lamination full"] == 1
        assert learning.solve("never seen") is False
    finally:
        learning.configure(None)


def test_the_curator_gets_both_buttons_and_the_reader_none():
    snap = {"enabled": True, "totals": {}, "misses": [{"key": "x", "n": 1}], "weak": [], "colour": [], "ignored": []}
    h = page_html(snap, curatable=True)
    assert ">Solved</button>" in h and ">Out of scope</button>" in h
    h = page_html(snap, curatable=False)
    assert ">Solved</button>" not in h and ">Out of scope</button>" not in h
