"""0.53.8 — a product, a variable or a value that is not in the release is refused, and gets no identity.

Found on 21 December 2026 with a file that described a coffee machine in addresses under ptpge.org/v1: the validator
answered that the product was not found, but the fingerprint step went on and would have registered a hash. And a real
brochure with one invented binding was reported as valid and complete, the binding as «not checked»."""
import copy

import ptpge_mcp.server as S
from ptpge_mcp.server import fingerprint_payload, validate_payload

B = "https://ptpge.org/v1/"
BROCHURE = {"product": B + "ordering/products/brochures", "bindings": [
    {"variable": B + "variables/configuration/setup-model", "value": B + "printing/configurations/setup-models/folded-sheet/single-fold"},
    {"variable": B + "variables/configuration/format", "value": B + "printing/configurations/formats/a-series/a5"},
    {"variable": B + "variables/configuration/orientation", "value": B + "printing/configurations/orientation/portrait"},
    {"variable": B + "variables/features/color-mode", "surface": "outside", "value": B + "printing/features/colors/cmyk"},
    {"variable": B + "variables/features/color-mode", "surface": "inside", "value": B + "printing/features/colors/cmyk"},
]}
COFFEE = {"product": B + "ordering/products/coffee-machines", "bindings": [
    {"variable": B + "variables/features/animal", "value": B + "printing/features/animals/elephant"},
    {"variable": B + "variables/features/cups", "value": 12},
]}


def _cache():
    from ptpge_mcp.config import Config
    from ptpge_mcp.data import VocabularyCache
    c = VocabularyCache(Config.from_env()); c.load()
    return c


class _NoRegister:
    def __init__(self): self.calls = []
    def register_async(self, h, s): self.calls.append(h)


def _fp(monkeypatch, cfg, c):
    reg = _NoRegister()
    monkeypatch.setattr(S, "_reg", reg)          # nothing leaves the test
    return fingerprint_payload(copy.deepcopy(cfg), c), reg.calls


def test_the_real_brochure_still_gets_its_identity(monkeypatch):
    c = _cache()
    r = validate_payload(c, copy.deepcopy(BROCHURE))
    assert r["validInEnvelope"] and r["complete"]
    out, calls = _fp(monkeypatch, BROCHURE, c)
    assert out["profiles"]["spec"]["sha256"] == "da650750a6b94bfdda47df9219a7bafcd2e3e4fe19a12c60c82222353748c1db"
    assert calls == [out["profiles"]["spec"]["sha256"]]


def test_a_product_that_is_not_in_the_release_gets_no_identity(monkeypatch):
    c = _cache()
    assert validate_payload(c, copy.deepcopy(COFFEE)).get("error") == "not_found"
    out, calls = _fp(monkeypatch, COFFEE, c)
    assert out.get("error") == "not_fingerprintable" and out.get("reason") == "not_found"
    assert "profiles" not in out
    assert calls == [], "a hash was registered for a product that does not exist"


def test_an_invented_variable_on_a_real_product_is_refused(monkeypatch):
    c = _cache()
    cfg = copy.deepcopy(BROCHURE)
    cfg["bindings"].append({"variable": B + "variables/features/animal", "value": B + "printing/features/animals/elephant"})
    r = validate_payload(c, copy.deepcopy(cfg))
    assert r["validInEnvelope"] is False
    assert [b["status"] for b in r["bindings"] if b["variable"].endswith("/animal")] == ["unknown_variable"]
    out, calls = _fp(monkeypatch, cfg, c)
    assert out.get("error") == "not_fingerprintable" and calls == []


def test_an_invented_value_on_a_variable_without_envelope_is_refused(monkeypatch):
    c = _cache()
    cfg = copy.deepcopy(BROCHURE)
    cfg["bindings"].append({"variable": B + "variables/finishing/folding", "value": B + "printing/completions/folding/ultra-giraffe"})
    r = validate_payload(c, copy.deepcopy(cfg))
    assert r["validInEnvelope"] is False
    assert [b["status"] for b in r["bindings"] if b["variable"].endswith("/folding")] == ["unknown_term"]
    out, calls = _fp(monkeypatch, cfg, c)
    assert out.get("error") == "not_fingerprintable" and calls == []


def test_numbers_and_real_terms_without_envelope_are_as_before():
    c = _cache()
    cfg = copy.deepcopy(BROCHURE)
    cfg["bindings"].append({"variable": B + "variables/order/quantity", "value": 500})
    r = validate_payload(c, cfg)
    assert r["validInEnvelope"] is True
    assert [b["status"] for b in r["bindings"] if b["variable"].endswith("/quantity")] == ["not_checked"]
