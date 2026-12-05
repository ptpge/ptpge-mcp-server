"""Register entries admitted since the last build of the register (0.49.0, SD-0120).

Admission to the PTPGE registers is mechanical, and ptpge.org performs it: an identity whose document validates is in the
register from that moment. The entry is published as a static file under ptpge.org/adopt/live/ — the same form as
/v1/<register>/<slug>.jsonld — and becomes part of the API with the next build. Until then the API (api.ptpge.org) does not
have it. This module lets every reader in this server see the register as it stands: the published entries plus the live ones,
and where both exist the one modified last.

Two steps since 0.50.0: the rule admits (review: pending), the steward reviews. A pending entry is returned when its own
address is asked for, with the field saying so, and is left out of the register's list.

One file is read (index.json, every live entry in full), cached for a minute. Any failure means «no live entries»: the
published register is always a correct answer, only an older one.
"""
from __future__ import annotations

import os
import re
import threading
import time
from typing import Any

LIVE_URL = os.getenv("PTPGE_LIVE_REGISTER_URL", "https://ptpge.org/adopt/live/index.json").strip()
_TTL = 60.0
_lock = threading.Lock()
_state: dict[str, Any] = {"at": 0.0, "rows": {}}
_ENTRY = re.compile(r"https://(?:api\.)?ptpge\.org/v1/(vendors|suppliers|organizations)/([a-z0-9][a-z0-9-]*?)(?:\.jsonld)?/?$")
_INDEX = re.compile(r"https://(?:api\.)?ptpge\.org/v1/(vendors|suppliers|organizations)(?:/index)?(?:\.jsonld)?/?$")
_REGISTERS = {"vendors": "ptpge:Vendor", "suppliers": "ptpge:Supplier", "organizations": "ptpge:Organization"}


def entries(client: Any) -> dict[str, dict]:
    """{identity URI: entry} for what has been admitted since the last build. Never raises."""
    if not LIVE_URL:
        return {}
    now = time.time()
    with _lock:
        if now - _state["at"] < _TTL:
            return _state["rows"]
    rows: dict[str, dict] = {}
    try:
        r = client.get(LIVE_URL, headers={"Accept": "application/json"})
        data = r.json() if getattr(r, "status_code", None) == 200 else None
        for e in (data.get("entries") if isinstance(data, dict) else None) or []:
            ident = e.get("id") if isinstance(e, dict) else None
            m = _ENTRY.match(ident or "")
            if m and e.get("type") == _REGISTERS[m.group(1)] and e.get("domain") and ident.startswith("https://ptpge.org/v1/"):
                rows[ident] = e
    except Exception:  # noqa: BLE001 — the published register stands
        rows = {}
    with _lock:
        _state["at"], _state["rows"] = now, rows
    return rows


def reset() -> None:
    with _lock:
        _state["at"], _state["rows"] = 0.0, {}


def with_live(client: Any, url: str, published: Any) -> Any:
    """What a reader should get for a register address: `published` is what the API answered (or None).
    An entry → the live one when there is no published one or the live one is newer. An index → its `narrower` plus the
    live identities of that register. Anything else → unchanged."""
    m = _ENTRY.match(url or "")
    if m and m.group(2) != "index":
        live = entries(client).get(f"https://ptpge.org/v1/{m.group(1)}/{m.group(2)}")
        if live and live.get("review") == "pending" and isinstance(published, dict):
            return published                           # a reviewed entry stands until the change to it is reviewed
        if live and (not isinstance(published, dict) or str(live.get("modified") or "") > str(published.get("modified") or "")):
            return live
        return published
    m = _INDEX.match(url or "")
    if m:
        # 0.50.0 (5.12.2026): an entry that waits for the steward's review answers at its own address but is not listed —
        # a search finds what has been reviewed.
        ids = [i for i, e in entries(client).items() if i.startswith(f"https://ptpge.org/v1/{m.group(1)}/") and e.get("review") != "pending"]
        if ids:
            base = dict(published) if isinstance(published, dict) else {"id": f"https://ptpge.org/v1/{m.group(1)}", "narrower": []}
            base["narrower"] = sorted({*(base.get("narrower") or []), *ids})
            return base
    return published
