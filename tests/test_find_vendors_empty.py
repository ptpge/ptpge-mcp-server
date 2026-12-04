"""0.45.1 — a declaration without offerings does not answer a product query (4.12.2026). No network."""
from __future__ import annotations

from ptpge_mcp import find

V = "https://ptpge.org/v1/"
OFFSET = V + "printing/technologies/printing-technologies/analog/offset"
DOCS = {
    "full": {"identity": V + "vendors/full", "name": "Full Shop", "domain": "full.example", "country": "NO",
             "capability": {"lines": [{"name": "Press", "technology": OFFSET, "substrates": [V + "printing/substrates/sheet-materials/paper"]}]},
             "offerings": [{"product": V + "ordering/products/posters", "name": "Posters", "line": 0, "supports": {}}]},
    "empty": {"identity": V + "vendors/empty", "name": "Empty Shop", "domain": "empty.example", "country": "BE",
              "capability": {"lines": []}, "offerings": []},
    "requests": {"identity": V + "vendors/requests", "name": "Requests Shop", "domain": "requests.example", "country": "NO",
                 "capability": {"lines": [{"name": "Press", "technology": OFFSET, "substrates": [V + "printing/substrates/sheet-materials/paper"]}]},
                 "offerings": [{"product": V + "ordering/products/posters", "name": "Posters", "line": 0, "supports": {}}],
                 "acceptsRequestsFor": [V + "ordering/products/calendars", V + "ordering/products/posters"]},
    "lines-only": {"identity": V + "vendors/lines-only", "name": "Lines Only", "domain": "lines.example", "country": "SE",
                   "capability": {"lines": [{"name": "Press", "technology": OFFSET, "substrates": [V + "printing/substrates/sheet-materials/paper"]}]},
                   "offerings": []},
}


def _patch(monkeypatch):
    monkeypatch.setattr(find, "_register", lambda client, kind: [{"id": V + "vendors/" + k, "identityClaimed": True, "_k": k} for k in DOCS])
    monkeypatch.setattr(find, "_doc_url", lambda entry, kind: "https://%s.example/.well-known/ptpge/declaration.json" % entry["_k"])
    monkeypatch.setattr(find, "_get", lambda client, url: DOCS[url.split("//")[1].split(".")[0]])


def _names(res):
    return sorted(v["name"] for v in res["vendors"])


def test_product_query_needs_an_offering(monkeypatch):
    _patch(monkeypatch)
    assert _names(find.find_vendors({"product": "posters"})) == ["Full Shop", "Requests Shop"]
    assert _names(find.find_vendors({"product": "stickers"})) == []           # was: the two shops without offerings


def test_product_query_reads_accepts_requests_for(monkeypatch):
    """0.46.0 (SD-0118): «who can make X» = an offering or a template the shop accepts a request for."""
    _patch(monkeypatch)
    cal = find.find_vendors({"product": "calendars"})
    assert _names(cal) == ["Requests Shop"]
    shop = cal["vendors"][0]
    assert shop["matchedOn"] == ["request"] and shop["offerings"] == []
    assert shop["acceptsRequestsFor"] == [V + "ordering/products/calendars", V + "ordering/products/posters"]
    assert find.find_vendors({"product": "calendars", "technology": "offset"})["count"] == 1
    by = {v["name"]: v for v in find.find_vendors({"product": "posters"})["vendors"]}
    assert by["Requests Shop"]["matchedOn"] == ["offering", "request"] and by["Full Shop"]["matchedOn"] == ["offering"]
    assert "matchedOn" not in find.find_vendors({})["vendors"][0]


def test_capability_queries_are_unchanged(monkeypatch):
    _patch(monkeypatch)
    assert _names(find.find_vendors({})) == ["Empty Shop", "Full Shop", "Lines Only", "Requests Shop"]
    assert _names(find.find_vendors({"technology": "offset"})) == ["Full Shop", "Lines Only", "Requests Shop"]   # a line answers it; no offerings needed
    assert _names(find.find_vendors({"technology": "offset", "product": "posters"})) == ["Full Shop", "Requests Shop"]
    assert _names(find.find_vendors({"country": "BE"})) == ["Empty Shop"]
