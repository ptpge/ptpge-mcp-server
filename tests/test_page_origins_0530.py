"""0.53.0 — which other sites may call /artwork and the JSON wrappers from a page is set on the server
(PTPGE_PAGE_ORIGINS, PTPGE_PAGE_ORIGIN_SUFFIXES). The code names no implementation."""
import pathlib, re
from starlette.testclient import TestClient
from ptpge_mcp import agent
from ptpge_mcp.server import build_app

BODY = {"product": "https://ptpge.org/v1/ordering/products/flyers", "bindings": []}


def _acao(client, origin):
    return client.options("/validate", headers={"Origin": origin, "Access-Control-Request-Method": "POST"}).headers.get("access-control-allow-origin")


def test_nothing_is_allowed_beyond_the_defaults_when_nothing_is_set(monkeypatch):
    monkeypatch.delenv("PTPGE_PAGE_ORIGINS", raising=False); monkeypatch.delenv("PTPGE_PAGE_ORIGIN_SUFFIXES", raising=False)
    assert agent.page_origins() == ([], [])
    c = TestClient(build_app())
    assert _acao(c, "https://shop.example") != "https://shop.example"
    assert _acao(c, "https://one.stores.example") != "https://one.stores.example"
    assert _acao(c, "https://ptpge.org") == "https://ptpge.org"                     # the specification's own site, as before


def test_exact_origins_and_one_label_under_a_suffix(monkeypatch):
    monkeypatch.setenv("PTPGE_PAGE_ORIGINS", "https://shop.example, https://www.shop.example/ ,http://plain.example,nonsense")
    monkeypatch.setenv("PTPGE_PAGE_ORIGIN_SUFFIXES", ".stores.example, stores.example, .x")
    assert agent.page_origins() == (["https://shop.example", "https://www.shop.example"], [".stores.example"])
    c = TestClient(build_app())
    for ok in ("https://shop.example", "https://www.shop.example", "https://one.stores.example"):
        assert _acao(c, ok) == ok
    for no in ("http://plain.example", "https://stores.example", "https://a.b.stores.example", "https://one.stores.example.evil.test", "https://evilstores.example"):
        assert _acao(c, no) != no


def test_the_code_names_no_implementation():
    src = pathlib.Path(agent.__file__).parent
    hits = [f.name for f in src.glob("*.py") if re.search(r"gutenlex|print\.page", f.read_text("utf-8"), re.I)]
    assert hits == [], hits
