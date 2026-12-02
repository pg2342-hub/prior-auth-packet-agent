"""Turn extracted fields into the intake decision. Rules decide; the model only reads.

1. Evidence guardrail: a field survives only if its quote is on the page it cites.
2. Live checks: NPPES for the prescriber, NLM ICD-10-CM for the code, the FDA label mapping for on-label use.
3. Completeness: each drug's required items (criteria.DRUGS) must be present.
4. Status: ready (submit), request_info (ask the prescriber's office), pharmacist_review (not on label).
"""

from __future__ import annotations

import re
from difflib import SequenceMatcher

from packet import criteria, lookups


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9/.]+", " ", s.lower()).strip()


def quote_on_page(quote: str, page_text: str) -> bool:
    q, p = _norm(quote), _norm(page_text)
    if not q:
        return False
    if q in p:
        return True
    # a fax read can differ by a character or two; accept a near-exact match of the whole quote
    m = SequenceMatcher(None, p, q, autojunk=False).find_longest_match(0, len(p), 0, len(q))
    if m.size >= 0.9 * len(q):
        return True
    window = p[max(0, m.a - m.b): max(0, m.a - m.b) + len(q) + 4]
    return SequenceMatcher(None, window, q, autojunk=False).ratio() >= 0.9


# identifiers must match the page exactly: a one-character misread of a member ID or NPI is a denial, not a typo
EXACT = {"member_id", "prescriber_npi", "icd10", "dob"}
# a screen or test result only counts when it is done; the quote itself must not say it is still to come
RESULTS = {"tb_screen", "hbv_screen", "dx_support"}
NOT_DONE = re.compile(r"\b(pending|ordered|to be (drawn|done|obtained)|scheduled|planned|will (order|obtain|draw|check))\b", re.I)


def _alnum(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def guard(fields: dict, pages: list[str]) -> tuple[dict, list[str]]:
    """Drop any field whose quote is not on its page. Returns (kept fields, names of dropped fields)."""
    kept, dropped = {}, []

    def ok(f, k):
        if not f or not 1 <= int(f.get("page", 0)) <= len(pages):
            return False
        quote, page = f.get("quote", ""), pages[int(f["page"]) - 1]
        if k in EXACT:
            return bool(_alnum(f.get("value", ""))) and _alnum(f["value"]) in _alnum(quote) and _norm(quote) in _norm(page)
        if k in RESULTS and NOT_DONE.search(quote):
            return False
        return quote_on_page(quote, page)

    for k, v in fields.items():
        if isinstance(v, list):
            good = [x for x in v if ok(x, k)]
            dropped += [k] * (len(v) - len(good))
            kept[k] = good
        elif v is None:
            kept[k] = None
        elif ok(v, k):
            kept[k] = v
        else:
            kept[k], _ = None, dropped.append(k)
    return kept, dropped


def _name_tokens(name: str) -> set[str]:
    stop = {"md", "do", "dr", "m.d.", "d.o.", "np", "pa", "phd"}
    return {t for t in re.findall(r"[a-z]+", name.lower()) if t not in stop and len(t) > 1}


def decide(case: dict, raw_fields: dict) -> dict:
    pages = case["pages"]
    f, dropped = guard(raw_fields, pages)
    issues: list[str] = []
    checks: dict = {}

    if not f.get("member_id"):
        issues.append("missing_member_id")
    dobs = {_norm(x["value"]) for x in f.get("dob") or []}
    if len(dobs) > 1:
        issues.append("dob_conflict")

    # prescriber: NPI checksum, then the NPPES registry
    npi = re.sub(r"\D", "", (f.get("prescriber_npi") or {}).get("value", ""))
    if not npi or not lookups.npi_checksum_ok(npi):
        issues.append("npi_not_found")
        checks["nppes"] = {"npi": npi, "found": False, "reason": "fails the NPI check digit" if npi else "no NPI"}
    else:
        reg = lookups.nppes(npi)
        checks["nppes"] = {"npi": npi, **reg}
        if not reg.get("found"):
            issues.append("npi_not_found")
        else:
            written = _name_tokens((f.get("prescriber_name") or {}).get("value", ""))
            registry = _name_tokens(f"{reg.get('first', '')} {reg.get('last', '')}")
            if not (written and registry and _name_tokens(reg.get("last", "")) <= written):
                issues.append("npi_name_mismatch")

    # drug and diagnosis
    drug = criteria.drug_key((f.get("drug") or {}).get("value"))
    checks["drug"] = drug
    if drug and f.get("drug"):
        checks["rxnorm"] = lookups.rxnorm(criteria.DRUGS[drug]["rxnorm_name"])
    codes = [x["value"].strip().upper() for x in f.get("icd10") or []]
    checks["icd10"] = {}
    for code in codes:
        res = lookups.icd10(code)
        checks["icd10"][code] = res
    valid = [c for c in codes if checks["icd10"][c]["exists"]]
    if not codes or len(valid) < len(codes):
        issues.append("icd_invalid")
    if drug and codes and not any(criteria.on_label(drug, c) for c in codes):
        issues.append("dx_not_on_label")

    # drug-specific items
    if drug:
        needs = criteria.DRUGS[drug]["needs"]
        if "tb_screen" in needs and not f.get("tb_screen"):
            issues.append("missing_tb_screen")
        if "hbv_screen" in needs and not f.get("hbv_screen"):
            issues.append("missing_hbv_screen")
        if "weight" in needs and not f.get("weight_kg"):
            issues.append("missing_weight")
        if "prior_therapy" in needs and not f.get("prior_therapies"):
            issues.append("missing_prior_therapy")
        if "dx_support" in needs and not f.get("dx_support"):
            issues.append("missing_dx_support")

    issues = sorted(set(issues))
    status = "ready" if not issues else ("pharmacist_review" if set(issues) & criteria.PHARMACIST else "request_info")
    return {"status": status, "issues": issues, "fields": f, "dropped": dropped, "checks": checks}


def office_request(case: dict, out: dict) -> str:
    """The fax back to the prescriber's office when the packet is not ready."""
    asks = [criteria.ISSUE_TEXT[i] for i in out["issues"] if i not in criteria.PHARMACIST]
    if not asks:
        return ""
    f = out["fields"]
    patient = (f.get("patient_name") or {}).get("value", "the patient")
    drug = (f.get("drug") or {}).get("value", "the ordered drug")
    lines = [f"Re: {patient}, referral for {drug}",
             "We received the referral and started the prior authorization. To submit it we still need:"]
    lines += [f"{n}. {a}" for n, a in enumerate(asks, 1)]
    lines.append("Please fax these back so we can submit the request.")
    return "\n".join(lines)
