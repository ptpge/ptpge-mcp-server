"""ptpge_check_domain / check.py — offline tests with a fake HTTP layer.

The real check talks to the domain and to ptpge.org; here every GET is
served from a dict so the logic (steps, verdict, missing) is tested
without the network. Schemas come from the repo next door when present,
otherwise the test is skipped.
"""
from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from ptpge_mcp import check as C

ROOT = Path(__file__).resolve().parents[2]
SCHEMAS = ROOT / "schemas"
FIX = ROOT / "tests" / "fixtures"
pytestmark = pytest.mark.skipif(not (SCHEMAS / "vendor-declaration-1.schema.json").exists(), reason="schemas not next door")


class FakeCache:
    """Enough of VocabularyCache for the check: get_term by URI."""
    def __init__(self, terms: dict[str, dict]):
        self._t = terms
    def get_term(self, uri):
        return self._t.get(uri)


def _vocab_from_fixture(*docs) -> FakeCache:
    """Every term URI in the fixtures exists; products are product templates; variables are elements."""
    terms = {}
    for d in docs:
        for _, uri in C._iter_term_uris(d):
            if uri.startswith(C.TERM_PREFIX + ("vendors/", "suppliers/", "schemas/")[0]) or "/vendors/" in uri or "/suppliers/" in uri or "/schemas/" in uri:
                continue
            t = {"id": uri, "prefLabel": {"en": uri.rsplit("/", 1)[-1].replace("-", " ").title()}, "status": "active"}
            if "/ordering/products/" in uri:
                t["elementType"] = "product"
            if "/variables/" in uri:
                t["level"] = "element"
            terms[uri] = t
    return FakeCache(terms)


def _transport(routes: dict[str, object]):
    """httpx MockTransport: url → dict (200 JSON) | int (status) | str (200 non-JSON)."""
    def handler(req: httpx.Request) -> httpx.Response:
        url = str(req.url)
        if url.startswith(C.SCHEMA_BASE):
            name = url[len(C.SCHEMA_BASE):].replace("/", "-")          # vendor-declaration/1.schema.json → vendor-declaration-1.schema.json
            f = SCHEMAS / name
            return httpx.Response(200, json=json.loads(f.read_text("utf-8"))) if f.exists() else httpx.Response(404)
        v = routes.get(url)
        if v is None:
            return httpx.Response(404)
        if isinstance(v, int):
            return httpx.Response(v)
        if isinstance(v, str):
            return httpx.Response(200, text=v)
        return httpx.Response(200, json=v)
    return httpx.MockTransport(handler)


@pytest.fixture(autouse=True)
def _patch_client(monkeypatch):
    """Each test sets `routes`; _client() returns a client over the mock transport."""
    state = {"routes": {}}
    monkeypatch.setattr(C, "_client", lambda: httpx.Client(transport=_transport(state["routes"]), follow_redirects=True))
    C._schema_cache.clear()
    C._org_index_cache.clear()
    yield state


def _trykkverk():
    decl = json.loads((FIX / "vendor-declaration-trykkverk-norge.json").read_text("utf-8"))
    man = json.loads((FIX / "ucp-manifest-trykkverk.json").read_text("utf-8"))
    return decl, man


def test_ready_domain(_patch_client):
    decl, man = _trykkverk()
    host = decl["domain"]
    _patch_client["routes"] = {
        f"https://{host}/.well-known/ucp": man,
        f"https://{host}/.well-known/ptpge/declaration.json": decl,
        decl["identity"].replace("https://ptpge.org/", "https://api.ptpge.org/") + ".jsonld": {"id": decl["identity"], "domain": host, "name": decl["name"]},
    }
    r = C.check_domain(host, _vocab_from_fixture(decl, man))
    assert r["verdict"] == "ready", r
    assert [s["status"] for s in r["steps"]] == ["ok", "ok", "ok", "skip", "skip"]   # 0.44.0: + the organization step (skipped for a shop)
    assert r["agentSees"]["name"] == decl["name"]
    assert r["agentSees"]["productCount"] == len(decl["offerings"])
    assert r["missing"] == []


def test_nothing_found(_patch_client):
    _patch_client["routes"] = {}
    r = C.check_domain("example.org", FakeCache({}))
    assert r["verdict"] == "none"
    assert r["steps"][0]["status"] == "fail" and r["steps"][1]["status"] == "fail"
    assert r["steps"][2]["status"] == "skip"
    assert {m["what"][:5] for m in r["missing"]} == {"A UCP", "A ven"}


def test_manifest_without_ptpge_block_is_partial(_patch_client):
    decl, man = _trykkverk()
    host = decl["domain"]
    _patch_client["routes"] = {
        f"https://{host}/.well-known/ucp": {"ucp": man["ucp"]},
        f"https://{host}/.well-known/ptpge/declaration.json": decl,
        decl["identity"].replace("https://ptpge.org/", "https://api.ptpge.org/") + ".jsonld": {"domain": host},
    }
    r = C.check_domain(host, _vocab_from_fixture(decl, man))
    assert r["verdict"] == "partial"
    assert r["steps"][0]["status"] == "warn"
    assert any("ptpge` block" in m["what"] for m in r["missing"])


def test_invalid_declaration_reports_schema_errors(_patch_client):
    decl, man = _trykkverk()
    host = decl["domain"]
    bad = dict(decl); bad.pop("capability")
    _patch_client["routes"] = {
        f"https://{host}/.well-known/ucp": man,
        f"https://{host}/.well-known/ptpge/declaration.json": bad,
    }
    r = C.check_domain(host, _vocab_from_fixture(decl, man))
    assert r["verdict"] == "partial"
    s = r["steps"][1]
    assert s["status"] == "fail" and any("capability" in e for e in s["errors"])
    assert r["steps"][2]["status"] == "ok" or r["steps"][2]["status"] == "fail"  # identity from manifest still checked


def test_unknown_term_is_an_error(_patch_client):
    decl, man = _trykkverk()
    host = decl["domain"]
    _patch_client["routes"] = {
        f"https://{host}/.well-known/ucp": man,
        f"https://{host}/.well-known/ptpge/declaration.json": decl,
        decl["identity"].replace("https://ptpge.org/", "https://api.ptpge.org/") + ".jsonld": {"domain": host},
    }
    vocab = _vocab_from_fixture(decl, man)
    dropped = decl["capability"]["technologies"][0]
    del vocab._t[dropped]
    r = C.check_domain(host, vocab)
    assert r["steps"][1]["status"] == "fail"
    assert any("unknown term" in e for e in r["steps"][1]["errors"])


def test_register_pointing_elsewhere_fails_identity(_patch_client):
    decl, man = _trykkverk()
    host = decl["domain"]
    _patch_client["routes"] = {
        f"https://{host}/.well-known/ucp": man,
        f"https://{host}/.well-known/ptpge/declaration.json": decl,
        decl["identity"].replace("https://ptpge.org/", "https://api.ptpge.org/") + ".jsonld": {"domain": "someone-else.example"},
    }
    r = C.check_domain(host, _vocab_from_fixture(decl, man))
    assert r["steps"][2]["status"] == "fail"
    assert r["verdict"] == "partial"


def test_supplier_catalogue_is_validated(_patch_client):
    cat = json.loads((FIX / "supplier-catalogue-lessebo.json").read_text("utf-8"))
    host = cat["domain"]
    _patch_client["routes"] = {f"https://{host}/.well-known/ptpge/catalogue.json": cat}
    r = C.check_domain(host, _vocab_from_fixture(cat))
    s = r["steps"][3]
    assert s["status"] == "ok", s
    assert r["agentSees"]["catalogueItems"] == len(cat["items"])


@pytest.mark.parametrize("raw,want", [
    ("trykkverk.no", "trykkverk.no"), ("https://www.Trykkverk.no/shop", "trykkverk.no"),
    ("TRYKKVERK.NO:443", "trykkverk.no"), ("not a domain", None), ("localhost", None), ("", None),
])
def test_normalise_domain(raw, want):
    assert C.normalise_domain(raw) == want


def test_tool_dispatch_routes_to_check(monkeypatch):
    from ptpge_mcp import server as S
    monkeypatch.setattr(C, "check_domain", lambda d, cache, document=None: {"domain": d, "verdict": "none", "document": document})
    assert S.tool_payload(None, "ptpge_check_domain", {"domain": "x.example"})["verdict"] == "none"
    assert S.tool_payload(None, "ptpge_check_domain", {"domain": "x.example", "document": "https://h/x.json"})["document"] == "https://h/x.json"


def test_supplier_only_domain_is_maker_ready(_patch_client):
    cat = json.loads((FIX / "supplier-catalogue-lessebo.json").read_text("utf-8"))
    host = cat["domain"]
    _patch_client["routes"] = {
        f"https://{host}/.well-known/ptpge/catalogue.json": cat,
        cat["identity"].replace("https://ptpge.org/", "https://api.ptpge.org/") + ".jsonld": {"domain": host, "name": cat["name"]},
    }
    r = C.check_domain(host, _vocab_from_fixture(cat))
    assert r["verdict"] == "maker", r
    assert r["steps"][2]["status"] == "ok" and "suppliers/" in r["steps"][2]["detail"]
    assert r["agentSees"]["catalogueIdentity"] == cat["identity"]
    assert r["missing"] == []


def test_hosted_document_override(_patch_client):
    decl, man = _trykkverk()
    host = decl["domain"]
    hosted = "https://files.example.org/trykkverk/declaration.json"
    _patch_client["routes"] = {
        f"https://{host}/.well-known/ucp": man,
        hosted: decl,
        decl["identity"].replace("https://ptpge.org/", "https://api.ptpge.org/") + ".jsonld": {"domain": host},
    }
    r = C.check_domain(host, _vocab_from_fixture(decl, man), document=hosted)
    s = r["steps"][1]
    assert s["url"] == hosted and s["status"] == "warn", s
    assert any("hosted" in w for w in s["warnings"])
    assert r["agentSees"]["identity"] == decl["identity"]


def _with_booklet(decl, cover_key="cover", fmt_scoped=False):
    """Trykkverk + a booklet offering with per-part weights (SD-0102)."""
    import copy
    V = C.TERM_PREFIX + "variables/"; W = C.TERM_PREFIX + "printing/substrates/sheet-materials/paper/paper-weights/"
    d = copy.deepcopy(decl)
    sup = {V + "configuration/format" + ("@cover" if fmt_scoped else ""): [C.TERM_PREFIX + "printing/configurations/formats/a-series/a5"],
           V + "substrate/substrate-weight@" + cover_key: [W + "medium-paper"],
           V + "substrate/substrate-weight@inside": [W + "light-medium-paper"]}
    d["offerings"].append({"product": C.TERM_PREFIX + "ordering/products/booklets", "name": "Booklet A5", "line": 0, "supports": sup, "pages": [8, 16]})
    return d


def _booklet_vocab(decl, man):
    vocab = _vocab_from_fixture(decl, man)
    su = C.TERM_PREFIX + "printing/configurations/setup-models/multi-page"
    vocab._t[C.TERM_PREFIX + "ordering/products/booklets"]["supportsSetupModel"] = [su]
    vocab._t[su] = {"id": su, "status": "active", "parts": [{"id": "cover", "surfaces": []}, {"id": "inside", "surfaces": []}]}
    return vocab


def _routes(decl, man):
    host = decl["domain"]
    return {f"https://{host}/.well-known/ucp": man, f"https://{host}/.well-known/ptpge/declaration.json": decl,
            decl["identity"].replace("https://ptpge.org/", "https://api.ptpge.org/") + ".jsonld": {"id": decl["identity"], "domain": host, "name": decl["name"]}}


def test_parts_in_supports_are_accepted(_patch_client):
    decl, man = _trykkverk()
    decl = _with_booklet(decl)
    _patch_client["routes"] = _routes(decl, man)
    r = C.check_domain(decl["domain"], _booklet_vocab(decl, man))
    assert r["steps"][1]["status"] == "ok", r["steps"][1]


def test_unknown_part_and_non_substrate_scope_are_errors(_patch_client):
    decl, man = _trykkverk()
    decl = _with_booklet(decl, cover_key="spine", fmt_scoped=True)
    _patch_client["routes"] = _routes(decl, man)
    r = C.check_domain(decl["domain"], _booklet_vocab(decl, man))
    errs = " ".join(r["steps"][1]["errors"])
    assert "'spine' is not a part" in errs and "parts: cover, inside" in errs
    assert "only the substrate variables take a part scope" in errs


def test_check_page_renders_report_server_side(_patch_client):
    """SD-0105: with ?domain= the report is static HTML — lines and offerings in labels, provenance, indexable when ready."""
    from ptpge_mcp.checkpage import check_html_for
    decl, man = _trykkverk()
    _patch_client["routes"] = _routes(decl, man)
    r = C.check_domain(decl["domain"], _vocab_from_fixture(decl, man))
    assert r["agentSees"]["lines"] and r["agentSees"]["offerings"]
    h = check_html_for(r)
    assert "What the declaration says" in h and "The file is the source" in h and 'data-ssr="1"' in h
    assert 'content="index,follow"' in h
    assert "Folded Brochure A6" in h


# ---------------------------------------------------------------- 0.44.0: organization/1

ORG_ID = "https://ptpge.org/v1/organizations/example-network"
ORG_HOST = "network.example"


def _org(members=()):
    return {"schema": "https://ptpge.org/v1/schemas/organization/1", "schemaVersion": 1, "identity": ORG_ID, "name": "Example Network",
            "domain": ORG_HOST, "organizationType": "network", "members": list(members), "modified": "2026-11-23T08:00:00Z"}


def _org_routes(org, extra=None):
    r = {f"https://{ORG_HOST}/.well-known/ptpge/organization.json": org,
         ORG_ID.replace("https://ptpge.org/", "https://api.ptpge.org/") + ".jsonld": {"id": ORG_ID, "domain": ORG_HOST, "label": {"en": "Example Network"}}}
    r.update(extra or {})
    return r


def test_organization_only_domain_is_organization_ready(_patch_client):
    _patch_client["routes"] = _org_routes(_org())
    r = C.check_domain(ORG_HOST, FakeCache({}))
    assert r["verdict"] == "organization", r
    by = {s["id"]: s for s in r["steps"]}
    assert by["organization"]["status"] == "ok" and by["identity"]["status"] == "ok" and by["catalogue"]["status"] == "skip"
    assert r["agentSees"]["organizationIdentity"] == ORG_ID and r["agentSees"]["organizationMembers"] == []
    assert r["missing"] == []


def test_organization_members_are_resolved_against_their_declarations(_patch_client, monkeypatch):
    from ptpge_mcp import find
    a, b, c = (f"https://ptpge.org/v1/vendors/shop-{x}" for x in "abc")
    world = {
        "https://api.ptpge.org/v1/vendors/shop-a.jsonld": {"id": a, "label": {"en": "Shop A"}, "identityClaimed": True, "domain": "a.example"},
        "https://a.example/.well-known/ptpge/declaration.json": {"identity": a, "memberOf": [ORG_ID]},
        "https://api.ptpge.org/v1/vendors/shop-b.jsonld": {"id": b, "label": {"en": "Shop B"}, "identityClaimed": True, "domain": "b.example"},
        "https://b.example/.well-known/ptpge/declaration.json": {"identity": b},
    }
    monkeypatch.setattr(find, "_get", lambda client, url: world.get(url))
    _patch_client["routes"] = _org_routes(_org([a, b, c]))
    r = C.check_domain(ORG_HOST, FakeCache({}))
    got = {m["identity"].rsplit("-", 1)[-1]: m["status"] for m in r["agentSees"]["organizationMembers"]}
    assert got == {"a": "confirmed", "b": "unconfirmed", "c": "unknown"}
    assert "3 member(s) listed, 1 confirmed" in {s["id"]: s for s in r["steps"]}["organization"]["detail"]


def test_invalid_organization_document_is_partial(_patch_client):
    bad = _org(); bad["members"] = ["Shop A"]
    _patch_client["routes"] = _org_routes(bad)
    r = C.check_domain(ORG_HOST, FakeCache({}))
    assert r["verdict"] == "partial"
    assert {s["id"]: s for s in r["steps"]}["organization"]["status"] == "fail"


def test_organization_not_in_register_is_partial(_patch_client):
    _patch_client["routes"] = {f"https://{ORG_HOST}/.well-known/ptpge/organization.json": _org()}
    r = C.check_domain(ORG_HOST, FakeCache({}))
    assert r["verdict"] == "partial" and any("register entry" in m["what"] for m in r["missing"])


def test_validate_document_accepts_organization(_patch_client, monkeypatch):
    from ptpge_mcp import find
    monkeypatch.setattr(find, "_get", lambda client, url: None)
    out = C.validate_document(_org(["https://ptpge.org/v1/vendors/shop-a"]), FakeCache({}))
    assert out["valid"] and out["schema"] == "organization/1"
    assert out["members"] == [{"identity": "https://ptpge.org/v1/vendors/shop-a", "name": None, "status": "unknown"}]


def test_claimed_organization_confirms_from_its_own_document(monkeypatch):
    from ptpge_mcp import find
    me = "https://ptpge.org/v1/vendors/shop-a"
    world = {
        "https://api.ptpge.org/v1/organizations/example-network.jsonld": {"id": ORG_ID, "label": {"en": "Example Network"}, "identityClaimed": True,
                                                                         "domain": ORG_HOST, "members": []},
        f"https://{ORG_HOST}/.well-known/ptpge/organization.json": _org([me]),
    }
    monkeypatch.setattr(find, "_get", lambda client, url: world.get(url))
    rv = find.relations_view(None, {"identity": me, "memberOf": [ORG_ID]})
    assert rv["memberOf"][0]["status"] == "confirmed"          # from the document, though the register entry lists nobody
    world[f"https://{ORG_HOST}/.well-known/ptpge/organization.json"] = _org([])
    assert find.relations_view(None, {"identity": me, "memberOf": [ORG_ID]})["memberOf"][0]["status"] == "unconfirmed"
    del world[f"https://{ORG_HOST}/.well-known/ptpge/organization.json"]
    assert find.relations_view(None, {"identity": me, "memberOf": [ORG_ID]})["memberOf"][0]["status"] == "unknown"


def test_empty_domain_of_an_unclaimed_organization_gets_the_right_advice(_patch_client):
    _patch_client["routes"] = {
        "https://api.ptpge.org/v1/organizations/index.jsonld": {"narrower": [ORG_ID]},
        ORG_ID.replace("https://ptpge.org/", "https://api.ptpge.org/") + ".jsonld": {"id": ORG_ID, "domain": ORG_HOST, "label": {"en": "Example Network"},
                                                                                      "identityClaimed": False},
    }
    r = C.check_domain(ORG_HOST, FakeCache({}))
    assert r["verdict"] == "none"
    assert "Organizations register, unclaimed" in r["summary"]
    assert [m["what"] for m in r["missing"]] == ["An organization document at /.well-known/ptpge/organization.json"]
    assert r["agentSees"]["registerOrganization"]["identity"] == ORG_ID
    # any other empty domain is unchanged
    r2 = C.check_domain("example.org", FakeCache({}))
    assert r2["verdict"] == "none" and {m["what"][:5] for m in r2["missing"]} == {"A UCP", "A ven"} and "registerOrganization" not in r2["agentSees"]
