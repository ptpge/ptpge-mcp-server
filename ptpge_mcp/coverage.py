"""What a print shop accepts follows from what it has (SD-0119, 4.12.2026).

The rule itself is the block below, kept identical to tools/coverage.py in the main repository (the reference) —
tests/test_coverage.py runs the published vectors against it. Reads the document only; nothing is fetched."""
from __future__ import annotations

V = "https://ptpge.org/v1/"


# ---- the rule (keep this block identical in every copy) -----------------------------------------------------
def _short(u):
    return u[len(V):] if isinstance(u, str) and u.startswith(V) else (u or "")


def _overlap(a: str, b: str) -> bool:
    return bool(a and b) and (a == b or a.startswith(b + "/") or b.startswith(a + "/"))


def lines_of(doc: dict) -> list[dict]:
    """The declaration's lines as the rule reads them. A catalogue item counts by its `class`; an item without
    one says nothing about the material, and the line's substrate is then not tested (`subs_unknown`).
    Finishing is kept in two pools: what the shop does itself, and what a partner does (the line's
    `finishingOutsourced`, a finishing machine with `operated: partner`, or everything on a partner-operated line).
    Who operates: the machine says; else the line; else the line's site; else the shop itself."""
    out = []
    site_op = {s.get("id"): s.get("operated") for s in (doc.get("sites") or []) if isinstance(s, dict)}
    for ln in ((doc.get("capability") or {}).get("lines")) or []:
        if not isinstance(ln, dict):
            continue
        subs, unknown = [], False
        for s in ln.get("substrates") or []:
            if isinstance(s, str):
                subs.append(_short(s))
            elif isinstance(s, dict) and s.get("class"):
                subs.append(_short(s["class"]))
            elif isinstance(s, dict):
                unknown = True
        partner = (ln.get("operated") if ln.get("operated") in ("own", "partner") else site_op.get(ln.get("site"))) == "partner"
        own, out_ = [], [_short(x) for x in (ln.get("finishingOutsourced") or []) if isinstance(x, str)]
        (out_ if partner else own).extend(_short(x) for x in (ln.get("finishing") or []) if isinstance(x, str))
        for fm in ln.get("finishingMachines") or []:
            if isinstance(fm, dict):
                op = fm.get("operated") if fm.get("operated") in ("own", "partner") else ("partner" if partner else "own")
                (out_ if op == "partner" else own).extend(_short(x) for x in (fm.get("serves") or []) if isinstance(x, str))
        out.append({"tech": _short(ln.get("technology")), "subs": subs, "subs_unknown": unknown,
                    "cols": [_short(c) for c in (ln.get("colorModes") or []) if isinstance(c, str)],
                    "fin": own + out_, "fin_own": own, "partner": partner})
    return out


def envelope_of(term: dict) -> dict:
    g = lambda k: [_short(x) for x in (term.get(k) or []) if isinstance(x, str)]  # noqa: E731
    return {"tech": g("supportsTechnology"), "sub": g("supportsSubstrate"), "col": g("supportsColorMode"), "req": g("requiresFinishing")}


def _line_miss(ln: dict, env: dict) -> str | None:
    """None = this line carries the template's technology, substrate and colour mode; else the first one it lacks."""
    if env["tech"] and not any(_overlap(ln["tech"], e) for e in env["tech"]):
        return "technology"
    if env["sub"] and not ln["subs_unknown"] and not any(_overlap(s, e) for s in ln["subs"] for e in env["sub"]):
        return "substrate"
    if env["col"] and not any(_overlap(c, e) for c in ln["cols"] for e in env["col"]):
        return "colour mode"
    return None


def why_not(lines: list[dict], env: dict) -> str | None:
    """None = covered. Otherwise the first thing that is missing, in words a print shop can act on."""
    if not lines:
        return "no production line"
    misses = [_line_miss(ln, env) for ln in lines]
    if all(misses):
        order = ("colour mode", "substrate", "technology")          # say the nearest miss: the line that got furthest
        best = min(misses, key=order.index)
        return f"no line has a {best} the template allows" if best != "technology" else "no line has a printing technology the template allows"
    if env["req"]:
        pool = [f for ln in lines for f in ln["fin"]]
        if not any(_overlap(p, r) for p in pool for r in env["req"]):
            return "needs one of: " + ", ".join(r.rsplit("/", 1)[-1] for r in env["req"])
    return None


def production_of(lines: list[dict], env: dict) -> str | None:
    """Who makes a covered template: «in-house», «partly-outsourced» or «outsourced». None when it is not covered."""
    if why_not(lines, env) is not None:
        return None
    own_press = any(not ln["partner"] for ln in lines if _line_miss(ln, env) is None)
    own_fin = any(_overlap(p, r) for ln in lines for p in ln["fin_own"] for r in env["req"]) if env["req"] else own_press
    if own_press and own_fin:
        return "in-house"
    return "partly-outsourced" if (own_press or own_fin) else "outsourced"


def covered(doc: dict, templates: dict[str, dict]) -> dict:
    """{follows: [template URIs the declaration covers], not: {template URI: why}, production: {template URI: who}}
    for every product template given. `production` names only the covered templates that are NOT made wholly in-house
    («partly-outsourced», «outsourced»). `templates` maps a template's URI or path to its term (or to an envelope
    already made with envelope_of)."""
    lines = lines_of(doc)
    follows, no, prod = [], {}, {}
    for key, t in templates.items():
        env = t if set(t) >= {"tech", "sub", "col", "req"} and "id" not in t else envelope_of(t)
        uri = key if str(key).startswith(V) else V + str(key)
        w = why_not(lines, env)
        if w is None:
            follows.append(uri)
            who = production_of(lines, env)
            if who != "in-house":
                prod[uri] = who
        else:
            no[uri] = w
    return {"follows": sorted(follows), "not": dict(sorted(no.items())), "production": dict(sorted(prod.items()))}


def beyond(doc: dict, templates: dict[str, dict]) -> dict[str, str]:
    """What the document states in acceptsRequestsFor that does not follow from its own capability: {template URI: why}."""
    res = covered(doc, templates)
    return {u: res["not"][u] for u in (doc.get("acceptsRequestsFor") or []) if isinstance(u, str) and u in res["not"]}
# ---- end of the rule ---------------------------------------------------------------------------------------


def templates_from(cache) -> dict[str, dict]:
    """Every live product template in the vocabulary cache, by URI."""
    out = {}
    for uri, t in (cache.all_terms() if cache is not None else {}).items():
        if isinstance(t, dict) and t.get("elementType") == "product" and t.get("status") != "deprecated" and "/ordering/products/" in str(uri):
            out[uri] = t
    return out
