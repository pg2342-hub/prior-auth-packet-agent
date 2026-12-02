"""Live lookups against public healthcare APIs, with a recorded cache for offline runs.

    NPPES NPI Registry   https://npiregistry.cms.hhs.gov/api/   is the prescriber real, and is it this clinician
    NLM ICD-10-CM        https://clinicaltables.nlm.nih.gov/    is the code a complete, current code
    RxNorm (RxNav)       https://rxnav.nlm.nih.gov/REST/        normalize the drug as written
    openFDA drug label   https://api.fda.gov/drug/label.json    the label sentences each rule rests on

`scripts/refresh_lookups.py` calls every API live (GitHub Actions) and writes data/lookups.json.
Everything else reads that file, so CI and the demo page show exactly what the APIs returned.
Set LOOKUPS=live to bypass the cache.
"""

from __future__ import annotations

import json
import os
import time
import urllib.parse
import urllib.request
from pathlib import Path

CACHE = Path(__file__).resolve().parent.parent / "data" / "lookups.json"
UA = {"User-Agent": "prior-auth-packet-agent (github.com/pg2342-hub/prior-auth-packet-agent)"}

_cache: dict | None = None


def _load() -> dict:
    global _cache
    if _cache is None:
        _cache = json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}
    return _cache


def _get(url: str, tries: int = 4) -> dict | list:
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return {"_status": 404}
            if i == tries - 1:
                raise
        except Exception:
            if i == tries - 1:
                raise
        time.sleep(1.5 * (i + 1))
    raise RuntimeError("unreachable")


def _live() -> bool:
    return os.environ.get("LOOKUPS") == "live"


def _cached(key: str, fetch):
    c = _load()
    if not _live() and key in c:
        return c[key]
    if not _live():
        raise KeyError(f"{key} is not in data/lookups.json; run scripts/refresh_lookups.py")
    val = fetch()
    c[key] = val
    return val


# ---- NPPES -------------------------------------------------------------------------------------

def nppes(npi: str) -> dict:
    """{"found": bool, "first": str, "last": str, "credential": str, "status": str, "taxonomy": str}"""

    def fetch():
        q = urllib.parse.urlencode({"version": "2.1", "number": npi})
        res = _get(f"https://npiregistry.cms.hhs.gov/api/?{q}")
        rows = res.get("results") or [] if isinstance(res, dict) else []
        if not rows:
            return {"found": False}
        r = rows[0]
        b = r.get("basic", {})
        tax = next((t for t in r.get("taxonomies", []) if t.get("primary")), (r.get("taxonomies") or [{}])[0])
        return {"found": True, "type": r.get("enumeration_type"), "first": b.get("first_name", ""),
                "last": b.get("last_name", ""), "credential": b.get("credential", ""),
                "status": b.get("status", ""), "taxonomy": tax.get("desc", "")}

    return _cached(f"nppes:{npi}", fetch)


def npi_checksum_ok(npi: str) -> bool:
    """Luhn check with the 80840 prefix, as CMS defines for the NPI."""
    if not (npi.isdigit() and len(npi) == 10):
        return False
    digits = [int(c) for c in "80840" + npi]
    total = 0
    for i, d in enumerate(reversed(digits)):
        if i % 2 == 1:
            d *= 2
            d = d - 9 if d > 9 else d
        total += d
    return total % 10 == 0


# ---- ICD-10-CM -----------------------------------------------------------------------------------

def icd10(code: str) -> dict:
    """{"exists": bool, "description": str}. A category header (K50, G35) is not an exact match."""
    code = code.strip().upper()

    def fetch():
        q = urllib.parse.urlencode({"sf": "code", "terms": code, "maxList": 50})
        res = _get(f"https://clinicaltables.nlm.nih.gov/api/icd10cm/v3/search?{q}")
        pairs = res[3] if isinstance(res, list) and len(res) > 3 and res[3] else []
        hit = next((p for p in pairs if p[0].upper() == code), None)
        return {"exists": hit is not None, "description": hit[1] if hit else "",
                "children": len(pairs) if hit is None else 0}

    return _cached(f"icd:{code}", fetch)


# ---- RxNorm --------------------------------------------------------------------------------------

def rxnorm(name: str) -> dict:
    """{"rxcui": str|None, "name": str}: the closest RxNorm concept for a drug as written."""
    term = name.strip().lower()

    def fetch():
        q = urllib.parse.urlencode({"term": term, "maxEntries": 1})
        res = _get(f"https://rxnav.nlm.nih.gov/REST/approximateTerm.json?{q}")
        cands = (res.get("approximateGroup") or {}).get("candidate") or []
        if not cands:
            return {"rxcui": None, "name": ""}
        cui = cands[0]["rxcui"]
        props = _get(f"https://rxnav.nlm.nih.gov/REST/rxcui/{cui}/properties.json")
        return {"rxcui": cui, "name": ((props.get("properties") or {}).get("name") or "")}

    return _cached(f"rxnorm:{term}", fetch)


# ---- openFDA labels ------------------------------------------------------------------------------

def label(drug: str, query: str) -> dict:
    """{"brand": str, "set_id": str, "updated": str, "text": {section: str}} for the first matching label."""

    def fetch():
        q = urllib.parse.urlencode({"search": query, "limit": 1})
        res = _get(f"https://api.fda.gov/drug/label.json?{q}")
        rows = res.get("results") or [] if isinstance(res, dict) else []
        if not rows:
            return {"found": False}
        r = rows[0]
        sections = ["indications_and_usage", "boxed_warning", "dosage_and_administration",
                    "warnings_and_cautions", "contraindications"]
        text = {s: " ".join(r.get(s, []))[:20000] for s in sections if r.get(s)}
        of = r.get("openfda", {})
        return {"found": True, "brand": (of.get("brand_name") or [""])[0], "set_id": r.get("set_id", ""),
                "effective_time": r.get("effective_time", ""), "text": text}

    return _cached(f"label:{drug}", fetch)


def save() -> None:
    CACHE.write_text(json.dumps(_load(), indent=1, sort_keys=True) + "\n", encoding="utf-8")
