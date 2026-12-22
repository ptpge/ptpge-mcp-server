"""alsoOfferedBy — the validator names the template that takes what this one rejects (12.10.2026)."""
from ptpge_mcp.server import validate_payload, also_offered_by


def _cache():
    from ptpge_mcp.config import Config
    from ptpge_mcp.data import VocabularyCache
    c = VocabularyCache(Config.from_env()); c.load()
    return c


def test_poster_on_aluminium_composite_points_to_panel_prints():
    c = _cache()
    r = validate_payload(c, {"product": "ordering/products/posters", "bindings": [
        {"variable": "variables/configuration/format", "value": "printing/configurations/formats/a-series/a1"},
        {"variable": "variables/substrate/substrate-type", "value": "printing/substrates/board-materials/metal/aluminium/composite"},
        {"variable": "variables/features/color-mode", "value": "printing/features/colors/cmyk", "surface": "front"}]})
    assert r["validInEnvelope"] is False
    ids = [a["id"].rsplit("/", 1)[-1] for a in r["alsoOfferedBy"]]
    assert ids[0] == "panel-prints" and "posters" not in ids
    assert all(a["acceptsBindings"] == 3 for a in r["alsoOfferedBy"])
    assert "Panel Prints" in r["switchHint"]


def test_no_alternative_when_valid_or_when_nothing_fits():
    c = _cache()
    ok = validate_payload(c, {"product": "ordering/products/posters", "bindings": [
        {"variable": "variables/configuration/format", "value": "printing/configurations/formats/a-series/a1"}]})
    assert "alsoOfferedBy" not in ok
    assert also_offered_by(c, "https://ptpge.org/v1/ordering/products/posters",
                           [{"variable": "variables/substrate/substrate-type", "value": "printing/substrates/no-such-thing"}], "en") == []


def test_no_hint_to_switch_for_what_no_template_takes():
    """0.53.9: a variable or a value that is not in the specification is taken by no template; the hint was untrue."""
    c = _cache()
    good = [{"variable": "variables/configuration/setup-model", "value": "printing/configurations/setup-models/folded-sheet/single-fold"},
            {"variable": "variables/configuration/format", "value": "printing/configurations/formats/a-series/a5"},
            {"variable": "variables/configuration/orientation", "value": "printing/configurations/orientation/portrait"},
            {"variable": "variables/features/color-mode", "surface": "outside", "value": "printing/features/colors/cmyk"},
            {"variable": "variables/features/color-mode", "surface": "inside", "value": "printing/features/colors/cmyk"}]
    r = validate_payload(c, {"product": "ordering/products/brochures", "bindings": good + [
        {"variable": "variables/features/animal", "value": "printing/features/animals/elephant"}]})
    assert r["validInEnvelope"] is False and "switchHint" not in r and "alsoOfferedBy" not in r
    # an unknown value beside a value another template would take: still no hint, since not «every» value is taken
    r = validate_payload(c, {"product": "ordering/products/posters", "bindings": [
        {"variable": "variables/substrate/substrate-type", "value": "printing/substrates/board-materials/metal/aluminium/composite"},
        {"variable": "variables/features/animal", "value": "printing/features/animals/elephant"}]})
    assert "switchHint" not in r


def test_no_hint_to_switch_for_a_broken_rule():
    """A custom size without its measures is not cured by another product."""
    c = _cache()
    r = validate_payload(c, {"product": "ordering/products/mailer-boxes", "bindings": [
        {"variable": "variables/configuration/setup-model", "value": "printing/configurations/setup-models/structural"},
        {"variable": "variables/configuration/format", "value": "printing/configurations/formats/customized"},
        {"variable": "variables/features/color-mode", "surface": "outside", "value": "printing/features/colors/cmyk"}]})
    assert r["validInEnvelope"] is False and r.get("rules") and "switchHint" not in r
