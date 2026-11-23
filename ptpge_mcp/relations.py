"""PTPGE — relations a vendor states about other parties, and whether the other party confirms them.

Since 2026-11-22 a vendor-declaration/1 document may carry three kinds of pointer:

    partner      on a site, a press or a finishing machine — the vendor that operates it for the declaring vendor
    memberOf     top level — organizations (networks, associations, groups) the vendor belongs to
    producesFor  top level — the vendors this vendor produces for as a partner

Each is a statement by the declaring vendor and nothing more. It counts as CONFIRMED only when the other
party points back (the mutual-pointer rule):

    A.partner = B          confirmed when B's declaration lists A in producesFor
    A.memberOf has O       confirmed when O lists A in members — in its own organization/1 document when it has
                           published one, else in its register entry (an unclaimed organization)
    A.producesFor has B    confirmed when B's declaration names A as partner somewhere

Nobody approves anything by hand. `derive(doc)` lists the statements; `derive(doc, lookup)` also resolves them.
`lookup(uri)` returns the other party's document — a vendor's declaration, or an organization's own document
(its register entry while it has published none) —
or None when it cannot be read. Status is then one of:

    "stated"     no lookup was given, so nothing was checked
    "confirmed"  the other party points back
    "unconfirmed" the other party's document was read and does not point back
    "unknown"    the other party's document could not be read
"""
from __future__ import annotations

from typing import Callable, Optional

VENDOR = "https://ptpge.org/v1/vendors/"
ORG = "https://ptpge.org/v1/organizations/"


def _op(obj: dict | None, default: str) -> str:
    v = (obj or {}).get("operated")
    return v if v in ("own", "partner") else default


def partners_named(doc: dict) -> dict[str, list[str]]:
    """{partner URI: [where it is named]} — sites, presses and finishing machines, in document order.
    A machine without its own `partner` takes the partner of the line's site, when the machine is partner-operated."""
    out: dict[str, list[str]] = {}

    def add(uri, where):
        if isinstance(uri, str) and uri:
            out.setdefault(uri, [])
            if where not in out[uri]:
                out[uri].append(where)

    sites = {s.get("id"): s for s in (doc.get("sites") or []) if isinstance(s, dict)}
    for i, s in enumerate(doc.get("sites") or []):
        if isinstance(s, dict):
            add(s.get("partner"), f"sites[{i}]")
    for j, line in enumerate(((doc.get("capability") or {}).get("lines")) or []):
        line_op = _op(line, "own")
        site_partner = (sites.get(line.get("site")) or {}).get("partner")
        for key in ("presses", "finishingMachines"):
            for k, m in enumerate(line.get(key) or []):
                if not isinstance(m, dict):
                    continue
                if m.get("partner"):
                    add(m["partner"], f"capability.lines[{j}].{key}[{k}]")
                elif site_partner and _op(m, line_op) == "partner":
                    add(site_partner, f"capability.lines[{j}].{key}[{k}] (from site)")
    return out


def problems(doc: dict) -> list[str]:
    """What the JSON Schema cannot say: a pointer to oneself, and a partner named on equipment the vendor runs itself."""
    errs: list[str] = []
    me = doc.get("identity")
    for i, s in enumerate(doc.get("sites") or []):
        if isinstance(s, dict) and s.get("partner") == me:
            errs.append(f"sites[{i}].partner: a vendor cannot be its own partner")
    for j, line in enumerate(((doc.get("capability") or {}).get("lines")) or []):
        line_op = _op(line, "own")
        for key in ("presses", "finishingMachines"):
            for k, m in enumerate(line.get(key) or []):
                if not isinstance(m, dict) or not m.get("partner"):
                    continue
                where = f"capability.lines[{j}].{key}[{k}].partner"
                if m["partner"] == me:
                    errs.append(f"{where}: a vendor cannot be its own partner")
                if _op(m, line_op) != "partner":
                    errs.append(f"{where}: a partner is named, but the machine is operated by the vendor itself (operated is own, here or on the line)")
    if me in (doc.get("producesFor") or []):
        errs.append("producesFor: a vendor cannot produce for itself as a partner")
    return errs


def derive(doc: dict, lookup: Optional[Callable[[str], Optional[dict]]] = None) -> list[dict]:
    me = doc.get("identity")
    out: list[dict] = []

    def status(confirmed_by) -> str:
        if lookup is None:
            return "stated"
        try:
            return confirmed_by()
        except Exception:
            return "unknown"

    def read(uri):
        other = lookup(uri)  # type: ignore[misc]
        return other if isinstance(other, dict) else None

    for uri, where in partners_named(doc).items():
        def chk(uri=uri):
            other = read(uri)
            if other is None:
                return "unknown"
            return "confirmed" if me in (other.get("producesFor") or []) else "unconfirmed"
        out.append({"relation": "partner", "target": uri, "where": where, "status": status(chk)})
    for uri in doc.get("memberOf") or []:
        def chk(uri=uri):
            other = read(uri)
            if other is None:
                return "unknown"
            return "confirmed" if me in (other.get("members") or []) else "unconfirmed"
        out.append({"relation": "memberOf", "target": uri, "where": ["memberOf"], "status": status(chk)})
    for uri in doc.get("producesFor") or []:
        def chk(uri=uri):
            other = read(uri)
            if other is None:
                return "unknown"
            return "confirmed" if me in partners_named(other) else "unconfirmed"
        out.append({"relation": "producesFor", "target": uri, "where": ["producesFor"], "status": status(chk)})
    return out
