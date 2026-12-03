"""0.45.0 — order/1 and order-status/1 (proposed 3.12.2026) in the document check.
The schemas are read from the repository, so the test does not wait for them to be published."""
import copy
import json
import pathlib

import pytest

from ptpge_mcp import check
from ptpge_mcp.check import validate_document

ROOT = pathlib.Path(__file__).resolve().parents[2]
FX = lambda n: json.loads((ROOT / "tests/fixtures" / n).read_text())  # noqa: E731
ORDER, ALONE, STATUS = FX("order-trykkverk-brochure-a4.json"), FX("order-published-price-flyers-a5.json"), FX("order-status-confirmed.json")
QUO = FX("quote-trykkverk-brochure-a4.json")


@pytest.fixture(autouse=True)
def _local_schemas(monkeypatch):
    def local(client, key):
        name, ver = check.SCHEMAS[key]
        return json.loads((ROOT / "schemas" / f"{name}-{ver}.schema.json").read_text())
    monkeypatch.setattr(check, "_schema", local)


def test_order_after_quote_is_valid_and_repeats_the_three_fingerprints():
    out = validate_document(ORDER, None)
    assert out["schema"] == "order/1" and out["valid"], out["errors"]
    assert out["checked"]["fingerprint"] == {k: QUO["fingerprint"][k] for k in ("spec", "request", "offer")}


def test_order_at_published_price_stands_alone():
    assert "inReplyTo" not in ALONE
    out = validate_document(ALONE, None)
    assert out["valid"], out["errors"]


def test_order_with_another_vendor_breaks_the_offer_fingerprint():
    d = copy.deepcopy(ORDER); d["vendor"] = "https://ptpge.org/v1/vendors/someone-else"
    out = validate_document(d, None)
    assert not out["valid"] and any(e.startswith("fingerprint.offer") for e in out["errors"])


def test_order_rekeyed_configuration_is_refused():
    d = copy.deepcopy(ORDER)
    for b in d["configuration"]["bindings"]:
        if b["variable"].endswith("/configuration/format"):
            b["value"] = "https://ptpge.org/v1/printing/configurations/formats/a-series/a5"
    out = validate_document(d, None)
    assert not out["valid"] and any(e.startswith("fingerprint.spec") for e in out["errors"])


def test_order_in_reply_to_must_name_its_own_spec():
    d = copy.deepcopy(ORDER); d["inReplyTo"]["fingerprint"] = "0" * 64
    out = validate_document(d, None)
    assert not out["valid"] and any(e.startswith("inReplyTo.fingerprint") for e in out["errors"])


def test_order_status_is_valid_and_needs_a_reason_to_decline():
    assert validate_document(STATUS, None)["valid"]
    d = copy.deepcopy(STATUS); d["status"] = "declined"
    assert not validate_document(d, None)["valid"]
    d["reason"] = "cannot-deliver"
    assert validate_document(d, None)["valid"], validate_document(d, None)["errors"]
    d["reason"] = "other"; d.pop("note", None)
    assert not validate_document(d, None)["valid"]


def test_order_status_unknown_state_is_refused():
    d = copy.deepcopy(STATUS); d["status"] = "printing"
    assert not validate_document(d, None)["valid"]
