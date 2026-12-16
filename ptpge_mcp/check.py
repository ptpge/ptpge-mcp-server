"""Domain check — what an agent finds when it looks for PTPGE on a domain.

One function, ``check_domain(domain, cache)``, used by three doors:

* ``GET /check``            — the browser page (checkpage.py)
* ``GET /check.json?domain=`` — raw JSON for curl and other tools
* the MCP tool ``ptpge_check_domain``

It follows exactly the path an agent follows (SD-0101):

1. ``https://<domain>/.well-known/ucp``                — the UCP manifest; does it carry a ``ptpge`` block?
2. ``ptpge.declaration`` → ``/.well-known/ptpge/declaration.json`` — the vendor declaration
3. ``ptpge.identity``    → ``https://ptpge.org/v1/vendors/<slug>``  — the register entry; does it point back?
4. ``/.well-known/ptpge/catalogue.json``                — a supplier catalogue, if the domain is a maker
5. every term URI in the documents                     — exists in the vocabulary, not deprecated

Each document is validated against its published JSON Schema, fetched from
the API (``/v1/schemas/<name>/<n>.schema.json``) and cached in-process —
the schemas are never copied into this package. Vocabulary checks use the
server's own term index (VocabularyCache).

Nothing here writes anything anywhere. The check is read-only and leaves
no trace on the domain beyond the GETs.
"""
from __future__ import annotations

import json
import re
import threading
import time
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse

import httpx

TERM_PREFIX = "https://ptpge.org/v1/"
SCHEMA_BASE = "https://ptpge.org/v1/schemas/"
SCHEMAS = {
    "ucp-manifest/1":       ("ucp-manifest", 1),
    "vendor-declaration/1": ("vendor-declaration", 1),
    "supplier-catalogue/1": ("supplier-catalogue", 1),
    "organization/1":       ("organization", 1),
    "request/1":            ("request", 1),
    "quote/1":              ("quote", 1),
    "order/1":              ("order", 1),          # 0.45.0 (3.12.2026, proposed)
    "order-status/1":       ("order-status", 1),
}
UCP_PATH = "/.well-known/ucp"


def _own_host(host: str, domain: str) -> bool:
    """4.11: a storefront on a subdomain of the company's identity domain (bestill.itgrafisk.no under itgrafisk.no)
    is the vendor's own — the declaration says the identity domain, the register points at it, the host serves it."""
    d = (domain or "").strip().lower()
    return bool(d) and (host == d or host.endswith("." + d))
DECL_PATH = "/.well-known/ptpge/declaration.json"
CAT_PATH = "/.well-known/ptpge/catalogue.json"
ORG_PATH = "/.well-known/ptpge/organization.json"   # 0.44.0 (23.11.2026): a network or association
UA = "ptpge.org check (SD-0101; https://ptpge.org/check/)"
TIMEOUT = 8.0
MAX_BYTES = 2 * 1024 * 1024
_HOST_RE = re.compile(r"^([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")


# ---------------------------------------------------------------- result

@dataclass
class Step:
    id: str
    title: str
    status: str = "pending"          # ok | warn | fail | skip
    detail: str = ""
    url: str | None = None
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        d = {"id": self.id, "title": self.title, "status": self.status, "detail": self.detail}
        if self.url:
            d["url"] = self.url
        if self.errors:
            d["errors"] = self.errors
        if self.warnings:
            d["warnings"] = self.warnings
        return d


@dataclass
class Report:
    domain: str
    steps: list[Step] = field(default_factory=list)
    sees: dict[str, Any] = field(default_factory=dict)      # what an agent sees
    missing: list[dict[str, str]] = field(default_factory=list)  # what is missing, with where to fix it
    verdict: str = "none"                                   # none | partial | ready | maker | organization
    note: str = ""                                          # 0.44.1: replaces the verdict's standard summary when set
    checked_at: str = ""
    ms: int = 0

    def as_dict(self) -> dict:
        return {
            "domain": self.domain,
            "verdict": self.verdict,
            "summary": self.note or VERDICT_TEXT[self.verdict],
            "steps": [s.as_dict() for s in self.steps],
            "agentSees": self.sees,
            "missing": self.missing,
            "checkedAt": self.checked_at,
            "durationMs": self.ms,
            "how": "https://ptpge.org/adopt/",
        }


VERDICT_TEXT = {
    "none": "Nothing found — an agent looking for PTPGE on this domain finds no manifest and no declaration.",
    "partial": "Partly there — an agent finds PTPGE on this domain, but something is missing or invalid.",
    "ready": "Agent-ready — manifest, declaration and identity all resolve and validate.",
    "organization": "Organization-ready — the organization document and its identity resolve and validate; a shop manifest and declaration are not expected of a network or association.",
    "maker": "Maker-ready — the supplier catalogue and its identity resolve and validate; a shop manifest and declaration are not expected of a mill or equipment maker.",
}


# ---------------------------------------------------------------- schema cache

_schema_lock = threading.Lock()
_schema_cache: dict[str, tuple[float, dict]] = {}
_SCHEMA_TTL = 3600.0


def _schema(client: httpx.Client, key: str) -> dict:
    name, ver = SCHEMAS[key]
    url = f"{SCHEMA_BASE}{name}/{ver}.schema.json"
    now = time.time()
    with _schema_lock:
        hit = _schema_cache.get(url)
        if hit and now - hit[0] < _SCHEMA_TTL:
            return hit[1]
    r = client.get(url, headers={"Accept": "application/schema+json, application/json"})
    r.raise_for_status()
    sch = r.json()
    with _schema_lock:
        _schema_cache[url] = (now, sch)
    return sch


def _registry(client: httpx.Client):
    from referencing import Registry, Resource  # type: ignore
    reg = Registry()
    for key in SCHEMAS:
        try:
            sch = _schema(client, key)
        except Exception:  # noqa: BLE001 — 0.44.0: a schema that is not published yet must not break the others;
            continue       # the one being validated against is loaded (and fails loudly) in shape_errors itself
        reg = reg.with_resource(sch["$id"], Resource.from_contents(sch))
    return reg


def _shape_message(e) -> str:
    """One line a person can act on. jsonschema says «… is not valid under any of the given schemas» for oneOf/anyOf and
    stops there; the reason sits in e.context. Say, per allowed form, why the value is not that form (16.12.2026: a shop
    wrapped a substrate term in an object and could not tell from the message what was expected)."""
    if e.validator in ("oneOf", "anyOf") and e.context:
        forms: dict = {}
        for sub in e.context:
            path = list(sub.relative_schema_path)
            idx = path[0] if path and isinstance(path[0], int) else 0
            if sub.validator == "type":
                want = sub.validator_value
                msg = "not of type " + (" or ".join(want) if isinstance(want, list) else str(want))
            else:
                msg = sub.message
                if len(msg) > 110:
                    msg = msg[:107] + "…"
            forms.setdefault(idx, [])
            if len(forms[idx]) < 2 and msg not in forms[idx]:
                forms[idx].append(msg)
        parts = [f"form {i + 1}: " + "; ".join(m) for i, m in sorted(forms.items())]
        return ("matches none of the allowed forms (" + " | ".join(parts) + ")")[:400]
    return e.message[:200]


def shape_errors(client: httpx.Client, key: str, doc: Any) -> list[str]:
    """Validate ``doc`` against the published schema ``key``; return error strings ($.path: message)."""
    import jsonschema  # type: ignore
    sch = _schema(client, key)
    v = jsonschema.Draft202012Validator(sch, format_checker=jsonschema.FormatChecker(), registry=_registry(client))
    out = []
    for e in sorted(v.iter_errors(doc), key=lambda e: list(e.absolute_path)):
        where = "$" + "".join(f"[{p}]" if isinstance(p, int) else f".{p}" for p in e.absolute_path)
        out.append(f"{where}: {_shape_message(e)}")
    return out


# ---------------------------------------------------------------- fetch

def _client() -> httpx.Client:
    return httpx.Client(timeout=httpx.Timeout(connect=5.0, read=TIMEOUT, write=5.0, pool=5.0),
                        follow_redirects=True, max_redirects=3,
                        headers={"User-Agent": UA, "Accept": "application/json, application/ld+json;q=0.9, */*;q=0.1"})


# Hosts that timed out once in this check are not asked again: a domain that does not
# answer at all must still give a bounded report ("not reachable"), not 3 × timeout.
_DEAD_ATTR = "_ptpge_dead_hosts"


def _get_json(client: httpx.Client, url: str) -> tuple[int | None, Any, str | None]:
    """(status, parsed-or-None, error-text-or-None). A register address answers with the register as it stands:
    what the build has published plus what ptpge.org has admitted since (0.49.0, SD-0120 — live_register)."""
    status, data, err = _get_json_plain(client, url)
    if "ptpge.org/v1/" in url and ("/v1/vendors" in url or "/v1/suppliers" in url or "/v1/organizations" in url):
        from .live_register import with_live
        merged = with_live(client, url, data if isinstance(data, dict) else None)
        if merged is not None and merged is not data:
            return 200, merged, None
    return status, data, err


def _get_json_plain(client: httpx.Client, url: str) -> tuple[int | None, Any, str | None]:
    """(status, parsed-or-None, error-text-or-None)."""
    dead: set = getattr(client, _DEAD_ATTR, None) or set()
    host = urlparse(url).hostname or ""
    if host in dead:
        return None, None, "host not responding (earlier request timed out)"
    try:
        r = client.get(url)
    except httpx.TimeoutException as exc:
        dead.add(host)
        setattr(client, _DEAD_ATTR, dead)
        return None, None, f"timeout after {TIMEOUT:.0f}s ({type(exc).__name__})"
    except httpx.HTTPError as exc:
        return None, None, f"{type(exc).__name__}: {str(exc)[:160]}"
    if r.status_code != 200:
        return r.status_code, None, f"HTTP {r.status_code}"
    if len(r.content) > MAX_BYTES:
        return 200, None, f"larger than {MAX_BYTES // 1024} KB"
    try:
        return 200, r.json(), None
    except ValueError:
        return 200, None, "not JSON"


def _absent(status, err) -> str:
    if status == 200:
        return f"Found, but {err}."
    if err and (err.startswith("timeout") or err.startswith("host not responding")):
        return f"No answer from the domain ({err})."
    return f"Not found ({err})."


# ---------------------------------------------------------------- vocabulary walk

def _iter_term_uris(node, path="$"):
    if isinstance(node, dict):
        for k, v in node.items():
            if isinstance(k, str) and k.startswith(TERM_PREFIX):
                yield (f"{path}.{k}", k.partition("@")[0])   # supports keys may carry @part (SD-0102)
            yield from _iter_term_uris(v, f"{path}.{k}")
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from _iter_term_uris(v, f"{path}[{i}]")
    elif isinstance(node, str) and node.startswith(TERM_PREFIX):
        yield (path, node)


def _split_scope(key: str) -> tuple[str, str]:
    """`<variable>@<part>` → (variable, part); no scope → (key, ""). SD-0102."""
    var, _, part = key.partition("@")
    return var, part


def _setup_part_ids(cache, product_term: dict | None) -> set[str] | None:
    """Part ids declared by the setup models the product supports; None when unknown (no cache / no term)."""
    if cache is None or not product_term:
        return None
    ids: set[str] = set()
    for su in product_term.get("supportsSetupModel") or []:
        t = cache.get_term(str(su)) or {}
        for p in t.get("parts") or []:
            if isinstance(p, dict) and p.get("id"):
                ids.add(str(p["id"]))
    return ids


def check_supports_key(key: str, cache, product_term: dict | None, where: str, errors: list[str]) -> None:
    """One key of offerings[].supports: a variable, optionally `@<part>` on a substrate variable, the part declared by
    one of the product's setup models (SD-0102)."""
    var, part = _split_scope(key)
    vt = cache.get_term(var) if cache is not None else None
    short = var.removeprefix(TERM_PREFIX)
    if vt is not None and vt.get("level") != "element":
        errors.append(f"{where}: {short} is not a variable")
        return
    if not part:
        return
    if not short.startswith("variables/substrate/"):
        errors.append(f"{where}: {short}@{part} — only the substrate variables take a part scope")
        return
    ids = _setup_part_ids(cache, product_term)
    if ids is not None and part not in ids:
        errors.append(f"{where}: {short}@{part} — '{part}' is not a part of any setup model the product supports"
                      + (f" (parts: {', '.join(sorted(ids))})" if ids else " (the product's setup models declare no parts)"))


def _vocab_check(doc: dict, cache, step: Step, skip: set[str]) -> int:
    """Every term URI in ``doc`` must exist in the vocabulary; deprecated ones warn. Returns count checked."""
    n = 0
    if cache is None:
        return 0
    seen: set[str] = set()
    for path, uri in _iter_term_uris(doc):
        if uri in skip or uri.startswith((TERM_PREFIX + "suppliers/", TERM_PREFIX + "vendors/", TERM_PREFIX + "organizations/", TERM_PREFIX + "schemas/")):
            continue
        if uri in seen:
            continue
        seen.add(uri)
        n += 1
        term = cache.get_term(uri) if cache is not None else None
        if term is None:
            step.errors.append(f"{path}: unknown term {uri.removeprefix(TERM_PREFIX)}")
        elif term.get("status") == "deprecated":
            succ = term.get("replacedBy")
            step.warnings.append(f"{path}: {uri.removeprefix(TERM_PREFIX)} is deprecated" + (f" → {str(succ).removeprefix(TERM_PREFIX)}" if succ else ""))
    return n


def _lines_reading(decl: dict, cache) -> list[dict]:
    """Production lines as labelled summaries (SD-0105)."""
    out = []
    for ln in ((decl.get("capability") or {}).get("lines")) or []:
        if not isinstance(ln, dict):
            continue
        presses = [f"{_label(cache, p.get('supplier', ''))} {p.get('model', '')}".strip() for p in ln.get("presses") or [] if isinstance(p, dict)]
        subs = []
        for sub in ln.get("substrates") or []:
            if isinstance(sub, dict):
                g = sub.get("grammages") or []
                subs.append(f"{_label(cache, sub.get('supplier', ''))} {sub.get('item', '')}" + (f" ({'/'.join(str(x) for x in g)} g)" if g else ""))
            else:
                subs.append(_label(cache, str(sub)))
        mf = ln.get("maxFormatMm") or {}
        gw = ln.get("substrateWeightGsm") or {}
        out.append({
            "name": ln.get("name"),
            "technology": _label(cache, ln.get("technology", "")),
            "presses": presses,
            "maxFormatMm": f"{mf['width']:g} × {mf['height']:g}" if mf.get("width") and mf.get("height") else None,
            "weightGsm": f"{gw['min']:g}–{gw['max']:g}" if gw.get("min") is not None and gw.get("max") is not None else None,
            "colourModes": [_label(cache, c) for c in ln.get("colorModes") or []],
            "substrates": subs,
        })
    return out


def _offerings_reading(decl: dict, cache) -> list[dict]:
    """Offerings as labelled summaries (SD-0105): per variable the accepted values, in the vocabulary's words."""
    lines = ((decl.get("capability") or {}).get("lines")) or []
    out = []
    for o in decl.get("offerings") or []:
        if not isinstance(o, dict):
            continue
        sup = []
        for k, v in (o.get("supports") or {}).items():
            var, _, part = str(k).partition("@")
            sup.append({"variable": _label(cache, var) + (f" @{part}" if part else ""),
                        "values": [_label(cache, str(x)) for x in (v if isinstance(v, list) else [v])]})
        li = o.get("line")
        out.append({
            "name": o.get("name"),
            "product": _label(cache, o.get("product", "")),
            "productUri": o.get("product"),
            "line": lines[li].get("name") if isinstance(li, int) and 0 <= li < len(lines) and isinstance(lines[li], dict) else None,
            "supports": sup,
            "colour": o.get("colour"),
            "pages": o.get("pages"),
            "minimumQuantity": o.get("minimumQuantity"),
            "leadTimeWorkingDays": o.get("leadTimeWorkingDays"),
        })
    return out


def _label(cache, uri: str) -> str:
    t = cache.get_term(uri) if cache is not None else None
    if not t:
        return uri.removeprefix(TERM_PREFIX)
    lab = t.get("prefLabel") or t.get("label") or {}
    if isinstance(lab, dict):
        return lab.get("en") or next(iter(lab.values()), uri.removeprefix(TERM_PREFIX))
    return str(lab)


# ---------------------------------------------------------------- the check

def normalise_domain(raw: str) -> str | None:
    s = (raw or "").strip().lower()
    if "://" in s:
        s = urlparse(s).hostname or ""
    s = s.split("/", 1)[0].split(":", 1)[0].strip(".")
    if s.startswith("www."):
        s = s[4:]
    return s if _HOST_RE.match(s) else None


def check_domain(domain: str, cache=None, document: str | None = None) -> dict:
    """``document``: optional https URL of a declaration or catalogue hosted elsewhere
    than the known path (a register entry marked «hosted»). It replaces the known-path
    fetch for whichever document it turns out to be (by its ``schema`` field)."""
    t0 = time.time()
    host = normalise_domain(domain)
    rep = Report(domain=host or domain)
    hosted: str | None = document if (document and document.startswith("https://")) else None
    rep.checked_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    if not host:
        rep.steps.append(Step("domain", "Domain", "fail", "Not a valid hostname — try e.g. trykkverk.no"))
        rep.ms = int((time.time() - t0) * 1000)
        return rep.as_dict()

    with _client() as client:
        decl_url_from_manifest: str | None = None
        identity_from_manifest: str | None = None

        # 1 — UCP manifest -------------------------------------------------
        s1 = Step("ucp", "UCP manifest", url=f"https://{host}{UCP_PATH}")
        status, manifest, err = _get_json(client, s1.url)
        if manifest is None and hosted and _own_host(urlparse(hosted).hostname or "", host) and (urlparse(hosted).hostname or "") != host:
            # 4.11: the company's storefront lives on a subdomain (bestill.itgrafisk.no) — the manifest is there, not at the apex
            _alt = f"https://{urlparse(hosted).hostname}{UCP_PATH}"
            status2, manifest2, err2 = _get_json(client, _alt)
            if isinstance(manifest2, dict):
                s1.url, status, manifest, err = _alt, status2, manifest2, err2
                s1.warnings.append(f"not at https://{host}{UCP_PATH} — found on the storefront subdomain {urlparse(hosted).hostname}")
        if manifest is None:
            s1.status = "fail"
            s1.detail = _absent(status, err)
            rep.missing.append({"what": f"A UCP manifest at {UCP_PATH}", "why": "This is the first thing a checkout agent fetches; without it the shop is invisible to UCP.", "where": "https://ptpge.org/adopt/"})
        elif not isinstance(manifest, dict) or "ptpge" not in manifest:
            s1.status = "warn"
            s1.detail = "Found a UCP manifest, but it has no `ptpge` block — the agent sees a shop, not a printer."
            rep.missing.append({"what": "A `ptpge` block in the UCP manifest", "why": "The block tells the agent where the printer's identity, declaration and vocabulary are.", "where": "https://ptpge.org/v1/schemas/ucp-manifest/1"})
        else:
            try:
                errs = shape_errors(client, "ucp-manifest/1", manifest)
            except Exception as exc:  # schema fetch failed — report, do not crash the check
                errs = [f"schema unavailable: {exc}"]
            s1.errors = errs
            blk = manifest.get("ptpge") or {}
            decl_url_from_manifest = blk.get("declaration") if isinstance(blk, dict) else None
            identity_from_manifest = blk.get("identity") if isinstance(blk, dict) else None
            if decl_url_from_manifest and (urlparse(decl_url_from_manifest).hostname or "") != host:
                s1.errors.append(f"ptpge.declaration points at {urlparse(decl_url_from_manifest).hostname}, not {host} — same domain expected")
            if "print_profile" in manifest:
                s1.warnings.append("`print_profile` found — capability belongs in the declaration, not the manifest (SD-0101)")
            caps = (manifest.get("ucp") or {}).get("capabilities") or {}
            has_cap = "org.ptpge.print.identity" in caps if isinstance(caps, dict) else False
            if not has_cap:
                s1.warnings.append("capability org.ptpge.print.identity not declared under ucp.capabilities")
            s1.status = "fail" if s1.errors else ("warn" if s1.warnings else "ok")
            s1.detail = ("Valid ucp-manifest/1 with a ptpge block." if s1.status == "ok"
                         else f"ucp-manifest/1: {len(s1.errors)} error(s), {len(s1.warnings)} warning(s).")
            if s1.errors:
                rep.missing.append({"what": "A manifest that validates against ucp-manifest/1", "why": "; ".join(s1.errors[:3]), "where": "https://ptpge.org/v1/schemas/ucp-manifest/1"})
        rep.steps.append(s1)

        # 2 — vendor declaration ------------------------------------------
        hosted_doc = None
        if hosted:
            _st, hosted_doc, _err = _get_json(client, hosted)
            if not isinstance(hosted_doc, dict):
                hosted_doc = None
        hosted_schema = hosted_doc.get("schema") if hosted_doc else None
        decl_url = decl_url_from_manifest or f"https://{host}{DECL_PATH}"
        if hosted_schema == "https://ptpge.org/v1/schemas/vendor-declaration/1":
            decl_url = hosted
        s2 = Step("declaration", "Vendor declaration", url=decl_url)
        if hosted and decl_url == hosted:
            decl, status, err = hosted_doc, 200, None
            _hh = urlparse(hosted).hostname or ""
            if _hh == host or _hh.endswith("." + host):
                s2.warnings.append(f"served from {_hh} — the vendor's own domain, not the known path on {host}; the entry is marked «hosted»")   # 3.11: a storefront subdomain (bestill.itgrafisk.no)
            else:
                s2.warnings.append("hosted elsewhere than the known path — the entry is marked «hosted»")
        else:
            status, decl, err = _get_json(client, decl_url)
        declared_identity: str | None = None
        if decl is None:
            s2.status = "fail"
            s2.detail = _absent(status, err)
            rep.missing.append({"what": f"A vendor declaration at {DECL_PATH}", "why": "This is where the agent reads presses, substrates and offerings — the printer's own statement of what it can do.", "where": "https://ptpge.org/adopt/"})
        elif not isinstance(decl, dict):
            s2.status = "fail"
            s2.detail = "Found, but not a JSON object."
        else:
            try:
                errs = shape_errors(client, "vendor-declaration/1", decl)
            except Exception as exc:
                errs = [f"schema unavailable: {exc}"]
            s2.errors = errs
            if not errs:
                declared_identity = decl.get("identity")
                if decl.get("domain") != host and not _own_host(host, decl.get("domain") or ""):
                    s2.errors.append(f"domain says {decl.get('domain')!r}, but the document is served from {host}")
                elif decl.get("domain") != host:
                    s2.warnings.append(f"served from {host}, a subdomain of the identity domain {decl.get('domain')}")
                if urlparse(decl_url).path != DECL_PATH and decl_url != hosted:
                    s2.errors.append(f"served from {urlparse(decl_url).path}, the known path is {DECL_PATH}")
                if identity_from_manifest and declared_identity and identity_from_manifest != declared_identity:
                    s2.errors.append(f"manifest says identity {identity_from_manifest}, declaration says {declared_identity}")
                # semantic checks mirrored from tools/validate_declaration.py
                lines = ((decl.get("capability") or {}).get("lines")) or []
                _check_requests(decl, cache, s2.errors)
                _check_coverage(decl, cache, s2.warnings)     # 0.47.0 (SD-0119)
                for i, off in enumerate(decl.get("offerings") or []):
                    pt = cache.get_term(off.get("product", "")) if cache is not None else None
                    if pt is not None and pt.get("elementType") != "product":
                        s2.errors.append(f"offerings[{i}].product is not a product template")
                    if isinstance(off.get("line"), int) and off["line"] >= len(lines):
                        s2.errors.append(f"offerings[{i}].line = {off['line']} but capability.lines has {len(lines)} entries")
                    for var in (off.get("supports") or {}):
                        check_supports_key(var, cache, pt, f"offerings[{i}].supports", s2.errors)
                _check_sites(decl, s2.errors)
                _check_relations(decl, s2.errors)
                n = _vocab_check(decl, cache, s2, skip={declared_identity} if declared_identity else set())
                s2.detail = f"Valid vendor-declaration/1 · {n} term URIs checked." if not s2.errors else f"vendor-declaration/1: {len(s2.errors)} error(s)."
                if cache is None:
                    s2.warnings.append("vocabulary not checked (no term index)")
                # what the agent sees
                offs = decl.get("offerings") or []
                presses = ((decl.get("capability") or {}).get("presses")) or []
                subs = ((decl.get("capability") or {}).get("substrates")) or []
                rep.sees = {
                    "name": decl.get("name"),
                    "identity": declared_identity,
                    "country": decl.get("country"),
                    "vendorTypes": decl.get("vendorTypes"),
                    "products": [{"template": _label(cache, o.get("product", "")), "uri": o.get("product")} for o in offs],
                    "productCount": len(offs),
                    "pressCount": len(presses),
                    "substrateCount": len(subs),
                    "lineCount": len(lines),
                    "production": _production_view(decl),
                    "relations": _relations_view(client, decl),
                    "modified": decl.get("modified"),
                    "logo": bool(decl.get("logo")),
                    # SD-0105: what the declaration says, in vocabulary labels — read live, never stored.
                    "lines": _lines_reading(decl, cache),
                    "offerings": _offerings_reading(decl, cache),
                }
            else:
                s2.detail = f"Does not validate against vendor-declaration/1: {len(errs)} error(s)."
                rep.missing.append({"what": "A declaration that validates against vendor-declaration/1", "why": "; ".join(errs[:3]), "where": "https://ptpge.org/v1/schemas/vendor-declaration/1"})
            s2.status = "fail" if s2.errors else ("warn" if s2.warnings else "ok")
        rep.steps.append(s2)

        # 4 — supplier catalogue (optional) ---------------------------------
        cat_url = hosted if hosted_schema == "https://ptpge.org/v1/schemas/supplier-catalogue/1" else f"https://{host}{CAT_PATH}"
        s4 = Step("catalogue", "Supplier catalogue (makers only)", url=cat_url)
        catalogue_identity: str | None = None
        if hosted and cat_url == hosted:
            cat, status, err = hosted_doc, 200, None
            s4.warnings.append("hosted elsewhere than the known path — the entry is marked «hosted»")
        else:
            status, cat, err = _get_json(client, cat_url)
        if cat is None:
            s4.status = "skip"
            s4.detail = "None — expected only for mills, press and equipment makers."
        elif not isinstance(cat, dict):
            s4.status = "fail"
            s4.detail = "Found, but not a JSON object."
        else:
            try:
                errs = shape_errors(client, "supplier-catalogue/1", cat)
            except Exception as exc:
                errs = [f"schema unavailable: {exc}"]
            s4.errors = errs
            if not errs:
                items = cat.get("items") or []
                ids = [it.get("id") for it in items]
                dup = sorted({x for x in ids if ids.count(x) > 1})
                if dup:
                    s4.errors.append(f"duplicate item ids {dup}")
                for i, it in enumerate(items):
                    if it.get("parent") and it["parent"] not in ids:
                        s4.errors.append(f"items[{i}].parent {it['parent']} is not an item in this catalogue")
                catalogue_identity = cat.get("identity")
                if cat.get("domain") != host:
                    s4.errors.append(f"domain says {cat.get('domain')!r}, but the document is served from {host}")
                n = _vocab_check(cat, cache, s4, skip={catalogue_identity})
                s4.detail = f"Valid supplier-catalogue/1 · {len(items)} items · {n} term URIs checked." if not s4.errors else f"supplier-catalogue/1: {len(s4.errors)} error(s)."
                rep.sees["catalogueItems"] = len(items)
                rep.sees["catalogueIdentity"] = catalogue_identity
                rep.sees["catalogueName"] = cat.get("name")
                rep.sees["catalogueLogo"] = bool(cat.get("logo"))
            else:
                s4.detail = f"Does not validate against supplier-catalogue/1: {len(errs)} error(s)."
            s4.status = "fail" if s4.errors else ("warn" if s4.warnings else "ok")

        # 5 — organization document (optional; networks and associations) — 0.44.0
        org_url = hosted if hosted_schema == "https://ptpge.org/v1/schemas/organization/1" else f"https://{host}{ORG_PATH}"
        s5 = Step("organization", "Organization document (networks and associations only)", url=org_url)
        organization_identity: str | None = None
        if hosted and org_url == hosted:
            org, status, err = hosted_doc, 200, None
            s5.warnings.append("hosted elsewhere than the known path — the entry is marked «hosted»")
        else:
            status, org, err = _get_json(client, org_url)
        if org is None:
            s5.status = "skip"
            s5.detail = "None — expected only for networks, associations and groups."
        elif not isinstance(org, dict):
            s5.status = "fail"
            s5.detail = "Found, but not a JSON object."
        else:
            try:
                errs = shape_errors(client, "organization/1", org)
            except Exception as exc:
                errs = [f"schema unavailable: {exc}"]
            s5.errors = errs
            if not errs:
                organization_identity = org.get("identity")
                if org.get("domain") != host and org_url != hosted:
                    s5.errors.append(f"domain says {org.get('domain')!r}, but the document is served from {host}")
                members = _members_view(client, org)
                n_ok = sum(1 for m in members if m["status"] == "confirmed")
                s5.detail = (f"Valid organization/1 · {len(members)} member(s) listed, {n_ok} confirmed by the member's own declaration."
                             if not s5.errors else f"organization/1: {len(s5.errors)} error(s).")
                rep.sees["organizationIdentity"] = organization_identity
                rep.sees["organizationName"] = org.get("name")
                rep.sees["organizationType"] = org.get("organizationType")
                rep.sees["organizationLogo"] = bool(org.get("logo"))
                rep.sees["organizationMembers"] = members
            else:
                s5.detail = f"Does not validate against organization/1: {len(errs)} error(s)."
            s5.status = "fail" if s5.errors else ("warn" if s5.warnings else "ok")

        # 3 — identity in the register(s) ----------------------------------
        vendor_ident = declared_identity or identity_from_manifest
        s3 = Step("identity", "Identity in the register", url=vendor_ident or catalogue_identity or organization_identity)
        checks = []
        if vendor_ident:
            checks.append(("vendors", vendor_ident))
        if catalogue_identity:
            checks.append(("suppliers", catalogue_identity))
        if organization_identity:
            checks.append(("organizations", organization_identity))
        if not checks:
            s3.status = "skip"
            s3.detail = "No identity to check — none declared."
        else:
            details = []
            for register, ident in checks:
                if not ident.startswith(f"{TERM_PREFIX}{register}/"):
                    s3.errors.append(f"{ident} is not a {register[:-1]} identity (expected https://ptpge.org/v1/{register}/<slug>)")
                    continue
                api_ident = ident.replace("https://ptpge.org/v1/", "https://api.ptpge.org/v1/", 1)
                status, entry, err = _get_json(client, api_ident + ".jsonld")
                if entry is None:
                    status, entry, err = _get_json(client, api_ident)
                if not isinstance(entry, dict):
                    s3.errors.append(f"{ident}: not in the register ({err}) — claimed in the document but ptpge.org does not know it")
                    rep.missing.append({"what": f"A register entry for {ident}", "why": "An identity is permanent only once the register points at the domain; claim it on the adopt page.", "where": "https://ptpge.org/adopt/"})
                    continue
                reg_domain = (entry.get("domain") or "").strip().lower()
                _reg_doc_host = (urlparse(str(((entry.get("document") or {}).get("url")) or "")).hostname or "").lower()
                if reg_domain and reg_domain != host and not _own_host(host, reg_domain) and _reg_doc_host != host:
                    s3.errors.append(f"{ident}: register entry points at {reg_domain}, not {host}")
                    continue
                if reg_domain and reg_domain != host and _reg_doc_host == host:
                    s3.warnings.append(f"the register names {reg_domain}; this document is the hosted copy the register points at ({host})")   # 4.11: a hosted storefront before the shop's own domain
                _pending = entry.get("review") == "pending"       # 0.50.0: admitted by rule, the steward has not reviewed it yet
                details.append(f"{register}/{ident.rsplit('/', 1)[-1]} found" + (f", points at {host}" if reg_domain else "")
                               + (" — admitted by rule, the steward's review is pending and it is not in a published release yet" if _pending else ""))
                if _pending:
                    rep.sees["registerReview"] = "pending"
                rep.sees.setdefault("registerName", entry.get("name") or entry.get("prefLabel"))
            s3.status = "fail" if s3.errors else "ok"
            s3.detail = ("; ".join(details) + ".") if details and not s3.errors else f"{len(s3.errors)} problem(s)."
        rep.steps.extend([s3, s4, s5])

    # verdict ----------------------------------------------------------------
    by = {st.id: st for st in rep.steps}
    s_ucp, s_decl, s_id, s_cat = by["ucp"], by["declaration"], by["identity"], by["catalogue"]
    s_org = by["organization"]
    if s_org.status in ("ok", "warn") and s_decl.status == "fail" and s_ucp.status == "fail" and s_id.status == "ok" and s_cat.status in ("skip", "ok", "warn"):
        # a network or association: the organization document + identity is the whole story
        rep.missing = [m for m in rep.missing if not (m["what"].startswith("A UCP manifest") or m["what"].startswith("A vendor declaration"))]
        rep.verdict = "organization" if not rep.missing else "partial"
    elif s_org.status == "fail":
        rep.verdict = "partial"
    elif s_cat.status in ("ok", "warn") and s_decl.status == "fail" and s_ucp.status == "fail" and s_id.status == "ok":
        # a maker: catalogue + identity is the whole story (SD-0101)
        rep.missing = [m for m in rep.missing if not (m["what"].startswith("A UCP manifest") or m["what"].startswith("A vendor declaration"))]
        rep.verdict = "maker" if not rep.missing else "partial"
    elif s_decl.status == "fail" and s_ucp.status == "fail" and s_id.status in ("skip", "fail") and s_cat.status in ("skip", "fail") and s_org.status == "skip":
        rep.verdict = "none"
    elif all(st.status in ("ok", "warn") for st in (s_ucp, s_decl, s_id)) and s_cat.status != "fail" and not rep.missing:
        rep.verdict = "ready"
    else:
        rep.verdict = "partial"
    # 0.44.1 (23.11.2026): a domain with nothing on it that belongs to an unclaimed organization in the register is
    # not a print shop that forgot its manifest — say what it is and what it needs: one file, organization.json.
    if rep.verdict == "none":
        try:
            with _client() as client:
                known = _unclaimed_organization(client, host)
        except Exception:  # noqa: BLE001
            known = None
        if known:
            name = known.get("name") or known["identity"].rsplit("/", 1)[-1]
            rep.sees["registerOrganization"] = known
            rep.missing = [{"what": f"An organization document at {ORG_PATH}",
                            "why": (f"{name} is in the Organizations register, unclaimed. Publishing this file — who the organization is and "
                                    "the list of its members — and claiming the identity makes the organization the keeper of its own member list."),
                            "where": "https://ptpge.org/adopt/?register=organizations"}]
            s_org.detail = f"Not found. {name} is in the register as {known['identity']}, unclaimed — this is the file that claims it."
            rep.note = (f"Nothing published yet — {name} is in the Organizations register, unclaimed. A network or association needs one file, "
                        f"{ORG_PATH}; a shop manifest and a vendor declaration are not expected of it.")
    rep.ms = int((time.time() - t0) * 1000)
    return rep.as_dict()


_org_index_cache: dict[str, Any] = {}     # 0.44.2: {"at": time, "rows": [...]} — the unclaimed organizations, read once per ten minutes
_ORG_INDEX_TTL = 600.0


def _unclaimed_organizations(client) -> list[dict]:
    now = time.time()
    hit = _org_index_cache.get("rows")
    if hit is not None and now - _org_index_cache.get("at", 0) < _ORG_INDEX_TTL:
        return hit
    rows: list[dict] = []
    status, index, err = _get_json(client, "https://api.ptpge.org/v1/organizations/index.jsonld")
    if isinstance(index, dict):
        for uri in index.get("narrower") or []:
            status, entry, err = _get_json(client, str(uri).replace(TERM_PREFIX, "https://api.ptpge.org/v1/", 1) + ".jsonld")
            if not isinstance(entry, dict) or entry.get("identityClaimed"):
                continue
            dom = (entry.get("domain") or "").strip().lower()
            if not dom:
                continue
            lab = entry.get("label") if isinstance(entry.get("label"), dict) else {}
            rows.append({"identity": entry.get("id") or uri, "name": lab.get("en") or next(iter(lab.values()), None), "domain": dom})
        _org_index_cache["rows"] = rows
        _org_index_cache["at"] = now
    return rows


def _unclaimed_organization(client, host: str) -> dict | None:
    """The unclaimed entry in the Organizations register whose domain is ``host`` (or its apex), if any."""
    for r in _unclaimed_organizations(client):
        if r["domain"] == host or _own_host(host, r["domain"]):
            return {"identity": r["identity"], "name": r["name"], "claimed": False}
    return None


# ---------------------------------------------------------------- validate one document (SD-0108 / PTPGE Ready)

def _production_view(decl: dict) -> dict | None:
    """TN-2 for the /check report: where it produces and, per offering, in-house / partly / outsourced."""
    try:
        from .production import derive as _derive, summary as _summary
        return {"summary": _summary(decl),
                "offerings": [{"name": r["name"], "production": r["production"], "outsourced": r["outsourced"],
                               "countries": r["countries"]} for r in _derive(decl)]}
    except Exception:
        return None


def _members_view(client, org: dict) -> list[dict]:
    """0.44.0: the organization's member list, each member resolved against its own vendor declaration — confirmed
    when the declaration states memberOf this organization, unconfirmed when it was read and does not, unknown
    when it could not be read. Read live; nothing stored."""
    try:
        from .find import members_view
        return members_view(client, org)
    except Exception:  # noqa: BLE001
        return [{"identity": m, "name": None, "status": "unknown"} for m in (org.get("members") or [])]


def _check_relations(decl: dict, errors: list) -> None:
    """22.11.2026: what the schema cannot say — a partner named on equipment the vendor runs itself, a pointer to oneself."""
    try:
        from .relations import problems
        errors.extend(problems(decl))
    except Exception:  # noqa: BLE001
        pass


def _relations_view(client, decl: dict) -> dict | None:
    """Partners, memberships and customers as stated, each resolved against the other party's own document."""
    try:
        from .find import relations_view
        return relations_view(client, decl)
    except Exception:  # noqa: BLE001
        return None


def _check_requests(decl: dict, cache, errors: list) -> None:
    """0.46.0 (SD-0118): `acceptsRequestsFor` names product templates — the schema checks the address, this the term."""
    if cache is None:
        return
    for i, p in enumerate(decl.get("acceptsRequestsFor") or []):
        t = cache.get_term(p) if isinstance(p, str) else None
        if t is not None and t.get("elementType") != "product":
            errors.append(f"acceptsRequestsFor[{i}] is not a product template")


def _check_coverage(decl: dict, cache, warnings: list) -> dict | None:
    """0.47.0 (SD-0119): what the shop accepts must follow from what it has. `acceptsRequestsFor` is recomputed from
    the capability in the same document; a template stated there that the lines do not carry is named in a warning —
    the document is still valid (the schema is met), but the statement does not follow from the shop's own words."""
    if cache is None or not isinstance(decl.get("acceptsRequestsFor"), list):
        return None
    try:
        from .coverage import covered, templates_from
        tpl = templates_from(cache)
        if not tpl or not any(t.get("requiresFinishing") or t.get("supportsTechnology") for t in tpl.values()):
            return None      # the vocabulary on hand carries no envelopes — say nothing rather than guess
        res = covered(decl, tpl)
    except Exception:  # noqa: BLE001 — never fail a check over the derived view
        return None
    stated = [u for u in decl["acceptsRequestsFor"] if isinstance(u, str)]
    not_covered = {u: res["not"][u] for u in stated if u in res["not"]}
    for u, why in not_covered.items():
        i = decl["acceptsRequestsFor"].index(u)
        warnings.append(f"acceptsRequestsFor[{i}]: {u.rsplit('/', 1)[-1]} does not follow from the capability — {why}")
    return {"stated": len(stated), "follows": len(stated) - len(not_covered),
            "notCovered": {u.rsplit("/", 1)[-1]: w for u, w in not_covered.items()},
            # 0.49.0: who makes it — only the stated templates that are not made wholly in-house
            "production": {u.rsplit("/", 1)[-1]: w for u, w in res.get("production", {}).items() if u in stated},
            # 0.49.0: who makes it — only the stated templates that are not made wholly in-house
            "production": {u.rsplit("/", 1)[-1]: w for u, w in res.get("production", {}).items() if u in stated},
            "rule": "A template follows when one line has a technology, a substrate and a colour mode the template allows, "
                    "and the shop has one of the operations the template cannot be made without (requiresFinishing)."}


def _check_sites(decl: dict, errors: list) -> None:
    """SD-0114: sites[] ids unique; line.site must point at one."""
    ids = [s.get("id") for s in (decl.get("sites") or []) if isinstance(s, dict)]
    dup = sorted({x for x in ids if ids.count(x) > 1})
    if dup:
        errors.append(f"sites: duplicate ids {dup}")
    for j, ln in enumerate(((decl.get("capability") or {}).get("lines")) or []):
        if isinstance(ln, dict) and ln.get("site") and ln["site"] not in ids:
            errors.append(f"capability.lines[{j}].site '{ln['site']}' is not an id in sites[]")


def validate_document(doc: Any, cache=None) -> dict:
    """Validate ONE PTPGE document handed to us (not fetched): a vendor declaration, supplier
    catalogue, organization, request, quote, order, order status or UCP manifest. Three layers, like tools/validate_declaration.py:
    shape (published JSON Schema) · vocabulary (every term URI exists; deprecated warns) ·
    identity (request/quote: the fingerprints are recomputed from the configuration and must
    match — spec, request, and offer = request + the quote's vendor). Nothing is fetched from
    the document's domain; that is /check's job. Read-only, nothing stored."""
    t0 = time.time()
    out: dict[str, Any] = {"valid": False, "schema": None, "errors": [], "warnings": [], "checked": {}}
    if not isinstance(doc, dict):
        out["errors"].append("$: the document must be a JSON object")
        return _vd_finish(out, t0)
    schema = str(doc.get("schema") or "")
    key = schema.removeprefix(SCHEMA_BASE) if schema.startswith(SCHEMA_BASE) else None
    if key not in SCHEMAS:
        out["errors"].append("$.schema: must be one of " + ", ".join(SCHEMA_BASE + k for k in SCHEMAS))
        return _vd_finish(out, t0)
    out["schema"] = key
    with _client() as client:
        try:
            errs = shape_errors(client, key, doc)
        except Exception as exc:  # schema not reachable — say so, do not pretend
            out["errors"].append(f"shape: could not load the published schema ({exc})")
            return _vd_finish(out, t0)
    out["errors"].extend(errs)
    out["checked"]["shape"] = True
    step = Step("vocab", "Vocabulary")
    skip: set[str] = set()
    for k in ("identity", "vendor"):
        v = doc.get(k)
        if isinstance(v, str):
            skip.add(v)
    n = _vocab_check(doc, cache, step, skip)
    out["errors"].extend(step.errors); out["warnings"].extend(step.warnings)
    out["checked"]["vocabulary"] = n if cache is not None else None
    if cache is None:
        out["warnings"].append("vocabulary not checked (no term index)")
    # declaration semantics (same as /check)
    if key == "vendor-declaration/1" and cache is not None:
        lines = ((doc.get("capability") or {}).get("lines")) or []
        _check_requests(doc, cache, out["errors"])
        _cov = _check_coverage(doc, cache, out["warnings"])      # 0.47.0 (SD-0119)
        if _cov:
            out["checked"]["acceptsRequestsFor"] = _cov
        for i, off in enumerate(doc.get("offerings") or []):
            pt = cache.get_term(off.get("product", ""))
            if pt is not None and pt.get("elementType") != "product":
                out["errors"].append(f"offerings[{i}].product is not a product template")
            if isinstance(off.get("line"), int) and off["line"] >= len(lines):
                out["errors"].append(f"offerings[{i}].line = {off['line']} but capability.lines has {len(lines)} entries")
            for var in (off.get("supports") or {}):
                check_supports_key(var, cache, pt, f"offerings[{i}].supports", out["errors"])
        _check_sites(doc, out["errors"])
    if key == "vendor-declaration/1":
        _check_relations(doc, out["errors"])
    if key == "organization/1" and not out["errors"]:
        with _client() as client:
            out["members"] = _members_view(client, doc)
        out["membersRule"] = ("«confirmed» = the member's own vendor declaration states memberOf this organization; «unconfirmed» = it was "
                              "read and does not; «unknown» = it could not be read.")
    if key == "vendor-declaration/1" and not out["errors"]:
        with _client() as client:
            rv = _relations_view(client, doc)
        if rv:
            out["relations"] = rv
        # TN-2: production status per offering — in-house / partly / outsourced, derived from the equipment
        from .production import derive as _derive, summary as _summary
        try:
            out["production"] = {"summary": _summary(doc), "offerings": _derive(doc)}
        except Exception as exc:  # never fail validation over the derived view
            out["warnings"].append(f"production: not derived ({exc})")
    # identity: request/quote fingerprints (ptpge-cfs/1, SD-0108)
    if key in ("request/1", "quote/1", "order/1"):
        from .fingerprint import fingerprint as _fp
        cfg = doc.get("configuration"); fpd = doc.get("fingerprint") or {}
        if isinstance(cfg, dict) and isinstance(fpd, dict):
            try:
                spec = _fp(cfg, "spec"); req = _fp(cfg, "request")
                out["checked"]["fingerprint"] = {"spec": spec, "request": req}
                if fpd.get("spec") and fpd["spec"] != spec:
                    out["errors"].append(f"fingerprint.spec: stated {str(fpd['spec'])[:16]}… but the configuration serializes to {spec[:16]}…")
                if fpd.get("request") and fpd["request"] != req:
                    out["errors"].append(f"fingerprint.request: stated {str(fpd['request'])[:16]}… but the configuration's order bindings give {req[:16]}…")
                if key in ("quote/1", "order/1"):
                    irt = (doc.get("inReplyTo") or {}).get("fingerprint")
                    if irt and irt != spec:
                        out["errors"].append("inReplyTo.fingerprint must equal fingerprint.spec (the request's spec)")
                    if fpd.get("offer"):
                        vendor = doc.get("vendor")
                        if not vendor:
                            out["errors"].append("fingerprint.offer needs the document's vendor")
                        else:
                            cfgv = {"product": cfg.get("product"), "bindings": list(cfg.get("bindings") or []) +
                                    [{"variable": TERM_PREFIX + "variables/order/vendor", "value": vendor}]}
                            offer = _fp(cfgv, "offer"); out["checked"]["fingerprint"]["offer"] = offer
                            if fpd["offer"] != offer:
                                out["errors"].append(f"fingerprint.offer: stated {str(fpd['offer'])[:16]}… but request + vendor gives {offer[:16]}…")
            except Exception as exc:
                out["errors"].append(f"fingerprint: configuration cannot be serialized — {exc}")
    return _vd_finish(out, t0)


def _vd_finish(out: dict, t0: float) -> dict:
    out["valid"] = not out["errors"]
    out["durationMs"] = int((time.time() - t0) * 1000)
    out["how"] = "https://ptpge.org/ready/"
    return out
