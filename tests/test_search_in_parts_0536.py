"""0.53.6: a query that names several things at once is read part by part before it is called a miss.
Found on /learning 17.12.2026: «matte lamination full» (84 times) found nothing, though Matte Lamination is a term."""
import time

import pytest

from ptpge_mcp import semantic
from ptpge_mcp.config import Config
from ptpge_mcp.data import VocabularyCache


def _t(path, label, alts=()):
    return {"id": "https://ptpge.org/v1/" + path, "notation": "P:X§" + label.upper().replace(" ", "-"),
            "label": {"en": label}, "altLabels": {"en": list(alts)}, "level": "element", "group": "features",
            "definition_en": ""}


@pytest.fixture
def cache(monkeypatch):
    monkeypatch.setattr(semantic, "query_sims", lambda q: None)   # lexical only: the rule is about owning words
    try:
        cfg = Config.from_env()
    except Exception:
        cfg = Config()
    c = VocabularyCache(cfg)
    c._version, c._terms, c._loaded_at = {"version": "t"}, {"@graph": []}, time.time()
    c._search_index = {"terms": [
        _t("printing/features/surface-finish/lamination", "Lamination"),
        _t("printing/features/surface-finish/lamination/matte", "Matte Lamination"),
        _t("printing/features/colors/cmyk", "CMYK", ["full colour", "full color"]),
        _t("printing/features/surface-finish/varnish/full-uv", "Full UV Varnish"),
    ]}
    c._build_indices()
    return c


def test_the_whole_query_still_finds_nothing(cache):
    assert cache.search("matte lamination full") == []


def test_read_in_parts_longest_owned_run_first(cache):
    hits, rest = cache.search_in_parts("matte lamination full colour")
    assert [(h["matchedPart"], h["prefLabel"]) for h in hits] == [("matte lamination", "Matte Lamination"), ("full colour", "CMYK")]
    assert rest == []


def test_a_word_no_term_owns_is_reported_not_guessed(cache):
    hits, rest = cache.search_in_parts("matte lamination full")
    assert [h["prefLabel"] for h in hits] == ["Matte Lamination"]
    assert rest == ["full"]          # «Full UV Varnish» only starts with it: not owned


def test_nothing_owned_is_still_nothing(cache):
    assert cache.search_in_parts("handbags airport") == ([], [])
    assert cache.search_in_parts("handbags") == ([], [])
    assert cache.search_in_parts("lamination") == ([], [])       # one word is never split
