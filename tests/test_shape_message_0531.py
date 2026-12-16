"""0.53.1 — a oneOf/anyOf failure says, per allowed form, why the value is not that form."""
import jsonschema

from ptpge_mcp.check import _shape_message

SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "oneOf": [
        {"type": "string", "pattern": "^https://ptpge\\.org/v1/printing/substrates/"},
        {"type": "object", "additionalProperties": False, "required": ["supplier", "item"],
         "properties": {"supplier": {"type": "string"}, "item": {"type": "string"}}},
    ],
}


def _messages(value):
    v = jsonschema.Draft202012Validator(SCHEMA)
    return [_shape_message(e) for e in v.iter_errors(value)]


def test_a_term_wrapped_in_an_object_is_explained():
    (msg,) = _messages({"term": "https://ptpge.org/v1/printing/substrates/sheet-materials/paper"})
    assert "not valid under any of the given schemas" not in msg
    assert "form 1: not of type string" in msg
    assert "'supplier' is a required property" in msg


def test_a_label_instead_of_an_address_is_explained():
    (msg,) = _messages("paper")
    assert "does not match" in msg and "form 2: not of type object" in msg


def test_other_errors_are_unchanged():
    v = jsonschema.Draft202012Validator({"type": "object", "required": ["a"]})
    assert [_shape_message(e) for e in v.iter_errors({})] == ["'a' is a required property"]


def test_the_message_is_bounded():
    assert all(len(m) <= 400 for m in _messages({"term": "x" * 2000}))
