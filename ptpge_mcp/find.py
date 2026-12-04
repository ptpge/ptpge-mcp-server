"""ptpge_find_vendors / ptpge_find_suppliers — the answer to «who can make this?» (0.42.0, 2026-11-04).

The register (api.ptpge.org/v1/vendors, /v1/suppliers) names companies and points at their own documents. This module
reads the register, fetches every claimed vendor's declaration (or supplier's catalogue) from the company's domain —
the file is the source — and filters on what the documents say: country, product template, printing technology,
certification, substrate. It never ranks by price and never quotes: PTPGE says *who can*, the shop's own UCP/MCP door
says *for how much*. Results carry the doors an agent needs next (manifest, declaration, identity).

Everything is read-only and cached in-process for ten minutes; nothing is stored.
"""
from __future__ import annotations

import re
import threading
import time
from typing import Any
from urllib.parse import urlparse

import httpx

from .relations import partners_named as _partners_named

API = "https://api.ptpge.org/v1/"
V1 = "https://ptpge.org/v1/"
_TTL = 600.0
_lock = threading.Lock()
_cache: dict[str, tuple[float, Any]] = {}


def _get(client: httpx.Client, url: str) -> Any:
    now = time.time()
    with _lock:
        hit = _cache.get(url)
        if hit and hit[0] > now:
            return hit[1]
    try:
        r = client.get(url, headers={"Accept": "application/json, application/ld+json"})
        data = r.json() if r.status_code == 200 else None
    except Exception:  # noqa: BLE001
        data = None
    if "/v1/vendors" in url or "/v1/suppliers" in url or "/v1/organizations" in url:      # 0.49.0 (SD-0120): the register as it stands
        from .live_register import with_live
        merged = with_live(client, url, data)
        with _lock:
            _cache[url] = (now + 60.0, merged)          # a live entry may arrive any minute
        return merged
    with _lock:
        _cache[url] = (now + (_TTL if data is not None else 60.0), data)
    return data


def _tail(uri: str) -> str:
    return str(uri or "").rstrip("/").rsplit("/", 1)[-1].lower()


def _path(uri: str) -> str:
    u = str(uri or "").strip()
    return u[len(V1):] if u.startswith(V1) else u.lstrip("/")


def _wants(value: str | None, uri: str) -> bool:
    """Does a term URI satisfy a filter given as full URI, /v1/ path, or bare slug? Parents match children
    (printing-technologies/digital matches digital/laser)."""
    if not value:
        return True
    v = _path(value).strip("/").lower()
    p = _path(uri).lower()
    return p == v or p.startswith(v + "/") or _tail(p) == v or p.endswith("/" + v)


def _register(client: httpx.Client, kind: str) -> list[dict]:
    idx = _get(client, f"{API}{kind}.jsonld") or {}
    out = []
    for uri in idx.get("narrower") or []:
        e = _get(client, uri.replace(V1, API) + ".jsonld")
        if isinstance(e, dict):
            out.append(e)
    return out


def _doc_url(entry: dict, kind: str) -> str | None:
    doc = entry.get("document") or {}
    if doc.get("url"):
        return str(doc["url"])
    d = (entry.get("domain") or "").strip().lower()
    if not d:
        return None
    return f"https://{d}/.well-known/ptpge/{'declaration' if kind == 'vendors' else 'catalogue'}.json"


def _name(entry: Any, lang: str = "en") -> str | None:
    lab = entry.get("label") if isinstance(entry, dict) else None
    if isinstance(lab, dict):
        return lab.get(lang) or lab.get("en") or next(iter(lab.values()), None)
    return entry.get("name") if isinstance(entry, dict) else None


def relations_view(client: httpx.Client, decl: dict, lang: str = "en") -> dict | None:
    """0.43.0 (22.11.2026): the partners, organizations and customers a declaration points at, each with whether the
    other party points back (the mutual-pointer rule — relations.py). Read live from the two documents; nothing is
    stored and nobody approves anything. None when the declaration states no relation."""
    from . import relations as rel

    def entry(uri: str) -> Any:
        return _get(client, uri.replace(V1, API) + ".jsonld")

    def lookup(uri: str) -> Any:
        e = entry(uri)
        if not isinstance(e, dict):
            return None
        if uri.startswith(rel.ORG):
            # 0.44.0: a claimed organization keeps its member list in its own organization/1 document; an
            # unclaimed one has only its register entry (members listed by the register).
            if e.get("identityClaimed"):
                d = _get(client, _org_doc_url(e) or "")
                return d if (isinstance(d, dict) and d.get("identity") == uri) else None
            return e
        url = _doc_url(e, "vendors")                   # a vendor's half is its own declaration
        return _get(client, url) if (url and e.get("identityClaimed")) else None

    try:
        rows = rel.derive(decl, lookup)
    except Exception:  # noqa: BLE001 — a derived view never breaks the reading
        return None
    if not rows:
        return None
    out: dict[str, list] = {"partners": [], "memberOf": [], "producesFor": []}
    for r in rows:
        item = {"identity": r["target"], "name": _name(entry(r["target"]), lang), "status": r["status"]}
        if r["relation"] == "partner":
            item["where"] = r["where"]
            out["partners"].append(item)
        else:
            out[r["relation"]].append(item)
    out = {k: v for k, v in out.items() if v}
    out["rule"] = ("Each relation is a statement by this vendor. «confirmed» = the other party points back (a partner lists "
                   "this vendor in producesFor; an organization lists it among its members, in its own document when it has "
                   "published one). «unconfirmed» = the other "
                   "party was read and does not. «unknown» = the other party's document could not be read.")
    return out


def _org_doc_url(entry: dict) -> str | None:
    doc = entry.get("document") or {}
    if doc.get("url"):
        return str(doc["url"])
    d = (entry.get("domain") or "").strip().lower()
    return f"https://{d}/.well-known/ptpge/organization.json" if d else None


def members_view(client: httpx.Client, org: dict, lang: str = "en") -> list[dict]:
    """0.44.0: an organization's members, each checked against the member's own declaration (memberOf)."""
    me = org.get("identity") or org.get("id")
    out = []
    for m in org.get("members") or []:
        e = _get(client, str(m).replace(V1, API) + ".jsonld")
        status = "unknown"
        if isinstance(e, dict) and e.get("identityClaimed"):
            url = _doc_url(e, "vendors")
            decl = _get(client, url) if url else None
            if isinstance(decl, dict):
                status = "confirmed" if me in (decl.get("memberOf") or []) else "unconfirmed"
        out.append({"identity": m, "name": _name(e, lang), "status": status})
    return out


def find_vendors(args: dict, cache=None) -> dict:
    member_of = (args.get("member_of") or args.get("memberOf") or "").strip() or None
    country = (args.get("country") or "").strip().upper() or None
    product = args.get("product") or None
    technology = args.get("technology") or None
    certification = args.get("certification") or None
    substrate = args.get("substrate") or None
    text = (args.get("text") or "").strip().lower() or None
    limit = max(1, min(int(args.get("limit") or 20), 50))
    lang = args.get("language") or "en"

    results: list[dict] = []
    considered = 0
    with httpx.Client(timeout=15.0, follow_redirects=True) as client:
        for entry in _register(client, "vendors"):
            considered += 1
            ident = entry.get("id") or ""
            if not entry.get("identityClaimed"):
                continue
            url = _doc_url(entry, "vendors")
            decl = _get(client, url) if url else None
            if not isinstance(decl, dict):
                continue
            cap = decl.get("capability") or {}
            lines = [l for l in (cap.get("lines") or []) if isinstance(l, dict)]
            sites = [s for s in (decl.get("sites") or []) if isinstance(s, dict)]
            offers = [o for o in (decl.get("offerings") or []) if isinstance(o, dict)]
            countries = sorted({str(s.get("country") or "").upper() for s in sites if s.get("country")} | ({str(decl.get("country")).upper()} if decl.get("country") else set()))
            if country and country not in countries:
                continue
            techs = sorted({str(l.get("technology")) for l in lines if l.get("technology")})
            if technology and not any(_wants(technology, t) for t in techs):
                continue
            certs = sorted({str(c) for s in sites for c in (s.get("certifications") or [])} | {str(c) for c in (cap.get("certifications") or [])})
            if certification and not any(_wants(certification, c) for c in certs):
                continue
            subs = sorted({str(x.get("substrate") if isinstance(x, dict) else x) for l in lines for x in (l.get("substrates") or [])})
            if substrate and not any(_wants(substrate, s) for s in subs):
                continue
            products = sorted({str(o.get("product")) for o in offers if o.get("product")})
            # 0.46.0 (SD-0118): templates the shop accepts a request for — «who can make X» reads offerings and this list
            accepts = sorted({str(u) for u in (decl.get("acceptsRequestsFor") or []) if isinstance(u, str)})
            req_hit = bool(product) and any(_wants(product, u) for u in accepts)
            # 0.49.0 (SD-0119): who makes a requested template — derived from the same declaration (operated,
            # finishingOutsourced); only the ones not made wholly in-house are named
            req_prod = {}
            if accepts and cache is not None:
                try:
                    from .coverage import covered, templates_from
                    _tp = templates_from(cache)
                    req_prod = {u: w for u, w in covered(decl, {u: _tp[u] for u in accepts if u in _tp}).get("production", {}).items()}
                except Exception:  # noqa: BLE001
                    req_prod = {}
            # TN-2: a certification reaches an offering through its production line (lines[].certifications narrows the
            # site; absent = inherits) — a Swan-licensed shop whose UV flatbed is outside the licence does not match
            # «posters + nordic-swan». Likewise technology and substrate are judged on the offering's own line.
            def _line_of(o):
                li = o.get("line")
                return lines[li] if isinstance(li, int) and 0 <= li < len(lines) else None
            def _offer_certs(o):
                ln = _line_of(o)
                lc = ln.get("certifications") if ln else None
                return {str(c) for c in lc} if isinstance(lc, list) else set(certs)
            def _offer_ok(o):
                if product and not (o.get("product") and _wants(product, str(o["product"]))):
                    return False
                ln = _line_of(o)
                if technology and ln and not _wants(technology, str(ln.get("technology") or "")):
                    return False
                if substrate and ln and not any(_wants(substrate, str(x.get("substrate") if isinstance(x, dict) else x)) for x in (ln.get("substrates") or [])):
                    return False
                if certification and not any(_wants(certification, c) for c in _offer_certs(o)):
                    return False
                return True
            matched_offers = [o for o in offers if _offer_ok(o)]
            # 0.45.1 (4.12.2026): a product is matched on offerings only — a shop that declares none cannot answer
            # «who makes calendars». Until now an empty declaration passed every product query (and was the only answer
            # to some). Technology, substrate and certification without a product stay capability questions: the lines
            # were judged above, and offerings narrow the answer only when the shop has any.
            if product and not matched_offers and not req_hit:
                continue
            if (technology or substrate or certification) and offers and not matched_offers and not req_hit:
                continue
            if member_of and not any(_wants(member_of, str(o)) for o in (decl.get("memberOf") or [])):
                continue
            hay = " ".join([str(decl.get("name") or ""), str(decl.get("legalName") or ""), str(decl.get("domain") or "")] + [str(s.get("city") or "") for s in sites]).lower()
            if text and text not in hay:
                continue
            host = urlparse(url).hostname if url else (decl.get("domain") or "")
            results.append({
                "identity": ident,
                "name": decl.get("name") or entry.get("label", {}).get(lang) if isinstance(entry.get("label"), dict) else decl.get("name"),
                "domain": decl.get("domain") or entry.get("domain"),
                "website": decl.get("website"),
                "countries": countries,
                "cities": sorted({str(s.get("city")) for s in sites if s.get("city")}),
                "products": products,
                "acceptsRequestsFor": accepts,
                **({"requestsProduction": req_prod} if req_prod else {}),
                "technologies": techs,
                "certifications": certs,
                "offerings": [{"product": o.get("product"), "name": o.get("name"), "minimumQuantity": o.get("minimumQuantity"),
                               "leadTimeWorkingDays": o.get("leadTimeWorkingDays")} for o in matched_offers[:12]],
                **({"matchedOn": [w for w, hit in (("offering", bool(matched_offers)), ("request", req_hit)) if hit]} if product else {}),
                "doors": {"declaration": url, "manifest": f"https://{host}/.well-known/ucp", "register": ident},
                "modified": decl.get("modified"),
            })
            if decl.get("memberOf") or decl.get("producesFor") or member_of or _partners_named(decl):
                rv = relations_view(client, decl, lang)
                if rv:
                    results[-1]["relations"] = rv
            if len(results) >= limit:
                break
    return {
        "query": {k: v for k, v in (("country", country), ("product", product), ("technology", technology), ("certification", certification),
                                     ("substrate", substrate), ("member_of", member_of), ("text", text)) if v},
        "considered": considered, "count": len(results), "vendors": results,
        "note": ("Who can — from each shop's own published declaration (the file is the source), never ranked, never priced. "
                 "A product matches on an offering (a narrowed configuration with terms) or on `acceptsRequestsFor` (the shop takes a "
                 "request for the whole template; ask for a quote) — `matchedOn` says which. "
                 "For price, lead time and an order: fetch the shop's manifest at doors.manifest and use the MCP endpoint it declares; "
                 "the spec fingerprint (ptpge_fingerprint) is the same key in every shop."),
    }


def find_suppliers(args: dict, cache=None) -> dict:
    """Makers in the register, with what their catalogue says they make (press models, paper series)."""
    makes = args.get("makes") or None           # a term path under printing/… the maker's `makes` covers
    text = (args.get("text") or "").strip().lower() or None
    limit = max(1, min(int(args.get("limit") or 20), 50))
    out: list[dict] = []
    considered = 0
    with httpx.Client(timeout=15.0, follow_redirects=True) as client:
        for entry in _register(client, "suppliers"):
            considered += 1
            mk = [str(m) for m in (entry.get("makes") or [])]
            if makes and not any(_wants(makes, m) for m in mk):
                continue
            label = entry.get("label", {}).get("en") if isinstance(entry.get("label"), dict) else entry.get("label")
            hay = " ".join([str(label or ""), str(entry.get("definition", {}).get("en", "") if isinstance(entry.get("definition"), dict) else "")] + [_tail(m).replace("-", " ") for m in mk]).lower()
            if text and text not in hay:
                continue
            url = _doc_url(entry, "suppliers") if entry.get("identityClaimed") else None
            cat = _get(client, url) if url else None
            items = [i for i in ((cat or {}).get("items") or []) if isinstance(i, dict)] if isinstance(cat, dict) else []
            out.append({"identity": entry.get("id"), "name": label, "website": entry.get("website"), "makes": mk,
                        "identityClaimed": bool(entry.get("identityClaimed")),
                        "catalogue": url if isinstance(cat, dict) else None,
                        "items": [{"kind": i.get("kind"), "name": i.get("name") or i.get("model") or i.get("label")} for i in items[:20]],
                        "itemCount": len(items)})
            if len(out) >= limit:
                break
    return {"query": {k: v for k, v in (("makes", makes), ("text", text)) if v}, "considered": considered, "count": len(out), "suppliers": out,
            "note": "Makers from the register; the catalogue (supplier-catalogue/1) is the maker's own file when the identity is claimed."}
