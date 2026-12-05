"""0.49.0 (SD-0120) — an identity ptpge.org has admitted is in the register for every reader here, before the next build."""
import pytest

from ptpge_mcp import live_register as lr
from ptpge_mcp import find, check

V = "https://ptpge.org/v1/"
API = "https://api.ptpge.org/v1/"
NEW = {"id": V + "vendors/ny-trykk", "type": "ptpge:Vendor", "label": {"en": "Ny Trykk"}, "domain": "nytrykk.example", "identityClaimed": True,
       "claimBasis": "mailbox-on-domain", "document": {"url": "https://host.example/d.json", "hosted": True, "valid": True}, "modified": "2026-12-04T18:00:00Z"}
OLD = {"id": V + "vendors/gammel", "type": "ptpge:Vendor", "label": {"en": "Gammel"}, "domain": "gammel.example", "modified": "2026-10-01T00:00:00Z"}
OLD_LIVE = dict(OLD, label={"en": "Gammel AS"}, modified="2026-12-04T18:00:00Z")


class R:
    def __init__(self, code, data):
        self.status_code, self._d, self.content = code, data, b"{}"

    def json(self):
        if self._d is None:
            raise ValueError("no json")
        return self._d


class Client:
    def __init__(self, live, api):
        self.live, self.api, self.calls = live, api, []

    def get(self, url, headers=None):
        self.calls.append(url)
        if url == lr.LIVE_URL:
            if isinstance(self.live, Exception):
                raise self.live
            return R(200 if self.live is not None else 404, self.live)
        return R(200, self.api[url]) if url in self.api else R(404, None)


@pytest.fixture(autouse=True)
def _fresh():
    lr.reset(); find._cache.clear()
    yield
    lr.reset(); find._cache.clear()


def _api():
    return {API + "vendors.jsonld": {"id": V + "vendors", "narrower": [OLD["id"]]}, API + "vendors/gammel.jsonld": OLD,
            API + "vendors/index.jsonld": {"id": V + "vendors", "narrower": [OLD["id"]]}}


def test_a_live_entry_is_in_the_register_and_a_newer_live_copy_wins():
    c = Client({"entries": [NEW, OLD_LIVE, {"id": V + "vendors/../x", "type": "ptpge:Vendor", "domain": "x"}, {"id": V + "suppliers/y", "type": "ptpge:Vendor", "domain": "y"}]}, _api())
    assert set(lr.entries(c)) == {NEW["id"], OLD["id"]}                                   # what is not a register entry is left out
    reg = find._register(c, "vendors")
    assert sorted(e["label"]["en"] for e in reg) == ["Gammel AS", "Ny Trykk"]
    assert check._get_json(c, API + "vendors/ny-trykk.jsonld") == (200, NEW, None)        # the API does not have it yet
    assert check._get_json(c, API + "vendors/gammel.jsonld")[1]["label"] == {"en": "Gammel AS"}
    assert check._get_json(c, API + "vendors/index.jsonld")[1]["narrower"] == sorted([OLD["id"], NEW["id"]])
    assert c.calls.count(lr.LIVE_URL) == 1                                                # one file, read once a minute


def test_the_published_entry_stands_when_it_is_the_newer_one_or_the_live_file_is_gone():
    c = Client({"entries": [dict(OLD_LIVE, modified="2026-09-01T00:00:00Z")]}, _api())
    assert check._get_json(c, API + "vendors/gammel.jsonld")[1] == OLD
    for broken in (None, {"nope": 1}, RuntimeError("down")):
        lr.reset(); find._cache.clear()
        c = Client(broken, _api())
        assert [e["id"] for e in find._register(c, "vendors")] == [OLD["id"]]
        assert check._get_json(c, API + "vendors/ny-trykk.jsonld")[0] == 404
        assert check._get_json(c, "https://nytrykk.example/.well-known/ptpge/declaration.json")[0] == 404   # other addresses are untouched


def test_only_register_addresses_are_touched():
    c = Client({"entries": [NEW]}, {API + "ordering/products/flyers.jsonld": {"id": V + "ordering/products/flyers"}})
    assert lr.with_live(c, API + "ordering/products/flyers.jsonld", {"a": 1}) == {"a": 1} and c.calls == []
    assert lr.with_live(c, "https://ptpge.org/v1/vendors/ny-trykk", None) == NEW
    assert lr.with_live(c, API + "suppliers.jsonld", {"narrower": []}) == {"narrower": []}


def test_an_entry_that_waits_for_review_answers_at_its_address_but_is_not_listed():
    """0.50.0 — two steps: the rule admits, the steward reviews. A search finds what has been reviewed."""
    pending = dict(NEW, review="pending")
    changed = dict(OLD_LIVE, review="pending")                                            # a reviewed entry claimed again under another name
    c = Client({"entries": [pending, changed]}, _api())
    assert [e["label"]["en"] for e in find._register(c, "vendors")] == ["Gammel"]         # the published, reviewed entry stands; the new one is not listed
    assert check._get_json(c, API + "vendors/ny-trykk.jsonld")[1]["review"] == "pending"  # its own address answers, and says so
    assert check._get_json(c, API + "vendors/index.jsonld")[1]["narrower"] == [OLD["id"]]
    lr.reset(); find._cache.clear()
    c = Client({"entries": [dict(NEW, review="approved", reviewedOn="2026-12-05")]}, _api())
    assert sorted(e["label"]["en"] for e in find._register(c, "vendors")) == ["Gammel", "Ny Trykk"]
