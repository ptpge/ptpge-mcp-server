"""0.53.2 — protocol revision 2025-11-25 is answered with itself; the others are answered as before."""
import re

import pytest

from ptpge_mcp.server import (LATEST_PROTOCOL_VERSION, SUPPORTED_PROTOCOL_VERSIONS, TOOL_DESCRIPTORS,
                              negotiate_protocol_version)


@pytest.mark.parametrize("v", ["2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25", "2026-07-28"])
def test_a_known_revision_is_answered_with_itself(v):
    assert negotiate_protocol_version(v) == v


@pytest.mark.parametrize("v", ["2099-01-01", "", None, 20251125])
def test_an_unknown_revision_is_answered_with_the_latest(v):
    assert negotiate_protocol_version(v) == LATEST_PROTOCOL_VERSION == "2026-07-28"


def test_the_list_is_in_order_and_the_latest_is_last():
    assert list(SUPPORTED_PROTOCOL_VERSIONS) == sorted(SUPPORTED_PROTOCOL_VERSIONS)


def test_tool_names_fit_the_2025_11_25_guidance():
    # SEP-986: 1–128 characters; letters, digits, underscore, hyphen, dot
    for t in TOOL_DESCRIPTORS:
        assert re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", t.name), t.name
