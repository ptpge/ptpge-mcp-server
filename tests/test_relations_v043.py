"""0.43.0 — partners, memberships and the mutual-pointer rule (vendor-declaration/1, 22.11.2026). No network:
the register and the other parties' documents are served from a dict."""
from __future__ import annotations

import filecmp
from pathlib import Path

import pytest

from ptpge_mcp import find, production, relations
from ptpge_mcp.check import _check_relations

V = "https://ptpge.org/v1/"
API = "https://api.ptpge.org/v1/"
ME, PARTNER, ORG = V + "vendors/shop-a", V + "vendors/shop-b", V + "organizations/example-network"
REPO = Path(__file__).resolve().parents[2]


def decl():
    return {
        "identity": ME, "name": "Shop A", "domain": "shop-a.example", "country": "NO",
        "memberOf": [ORG],
        "sites": [{"id": "oslo", "country": "NO", "operated": "own"},
                  {"id": "se", "country": "SE", "operated": "partner", "partner": PARTNER}],
        "capability": {"lines": [
            {"name": "Own", "site": "oslo", "technology": V + "printing/technologies/printing-technologies/offset",
             "presses": [{"supplier": V + "suppliers/heidelberg", "model": "X"}]},
            {"name": "Partner", "site": "se", "operated": "partner", "technology": V + "printing/technologies/printing-technologies/offset",
             "presses": [{"supplier": V + "suppliers/heidelberg", "model": "Y"}]}]},
        "offerings": [{"product": V + "ordering/products/flyers", "name": "Flyers", "line": 1, "supports": {}}],
    }


def world(partner_points_back: bool, org_lists: bool):
    return {
        API + "vendors/shop-b.jsonld": {"id": PARTNER, "label": {"en": "Shop B"}, "identityClaimed": True, "domain": "shop-b.example"},
        "https://shop-b.example/.well-known/ptpge/declaration.json": {"identity": PARTNER, "producesFor": [ME] if partner_points_back else []},
        API + "organizations/example-network.jsonld": {"id": ORG, "label": {"en": "Example Network"}, "members": [ME] if org_lists else []},
    }


@pytest.fixture
def served(monkeypatch):
    def use(w):
        monkeypatch.setattr(find, "_get", lambda client, url: w.get(url))
    return use


def test_copies_are_byte_identical():
    tools = REPO / "tools"
    if not tools.exists():
        pytest.skip("specification repository not alongside")
    assert filecmp.cmp(tools / "relations.py", Path(relations.__file__), shallow=False)
    assert filecmp.cmp(tools / "production_status.py", Path(production.__file__), shallow=False)


def test_confirmed_when_both_point(served):
    served(world(True, True))
    rv = find.relations_view(None, decl())
    assert rv["partners"][0] == {"identity": PARTNER, "name": "Shop B", "status": "confirmed",
                                 "where": ["sites[1]", "capability.lines[1].presses[0] (from site)"]}
    assert rv["memberOf"][0] == {"identity": ORG, "name": "Example Network", "status": "confirmed"}


def test_unconfirmed_when_one_sided(served):
    served(world(False, False))
    rv = find.relations_view(None, decl())
    assert rv["partners"][0]["status"] == "unconfirmed" and rv["memberOf"][0]["status"] == "unconfirmed"


def test_unknown_when_the_other_party_cannot_be_read(served):
    served({})
    rv = find.relations_view(None, decl())
    assert rv["partners"][0]["status"] == "unknown" and rv["memberOf"][0]["status"] == "unknown"
    assert rv["partners"][0]["name"] is None


def test_no_relations_no_view(served):
    served({})
    d = decl(); d.pop("memberOf"); d["sites"][1].pop("partner")
    assert find.relations_view(None, d) is None


def test_production_names_the_partner():
    r = production.derive(decl())[0]
    assert r["production"] == "outsourced" and r["partners"] == [PARTNER]
    assert r["steps"][0]["partner"] == PARTNER
    d = decl(); d["sites"][1].pop("partner")
    r = production.derive(d)[0]
    assert "partners" not in r and "partner" not in r["steps"][0]      # a partner need not be named


def test_problems_are_errors():
    d = decl(); d["capability"]["lines"][0]["presses"][0]["partner"] = PARTNER
    errs: list = []
    _check_relations(d, errs)
    assert any("operated by the vendor itself" in e for e in errs)
    d = decl(); d["producesFor"] = [ME]
    errs = []
    _check_relations(d, errs)
    assert any("produce for itself" in e for e in errs)
