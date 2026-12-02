"""Baseline: the template-and-keyword reader many intake teams start with.

It gets OCR text of each page (the generator's exact text, so OCR errors are not its problem) and
fills the same fields with labeled-field regexes and keyword hits. Same output shape as the Claude
step, so both go through the same checks and decision rules.
"""

from __future__ import annotations

import re


def _f(value, page, quote):
    return {"value": str(value), "page": page, "quote": quote}


def _first(pages, pattern, group=1, flags=re.I):
    for i, text in enumerate(pages, 1):
        for line in text.split("\n"):
            m = re.search(pattern, line, flags)
            if m:
                return _f(m.group(group).strip(), i, line.strip())
    return None


def _line_with(pages, pattern):
    for i, text in enumerate(pages, 1):
        for line in text.split("\n"):
            if re.search(pattern, line, re.I):
                return i, line.strip()
    return None


def extract(case: dict) -> dict:
    pages = case["pages"]
    out: dict = {}
    out["patient_name"] = _first(pages, r"Patient:\s*([A-Za-z ,]+?)(?:\s{2,}|$)")
    out["dob"] = [_f(m.group(1), i, line.strip()) for i, t in enumerate(pages, 1) for line in t.split("\n")
                  for m in [re.search(r"DOB:\s*(\d{2}/\d{2}/\d{4})", line)] if m]
    out["member_id"] = _first(pages, r"Member ID:\s*([A-Z0-9]{6,})", flags=0)
    out["payer"] = _first(pages, r"Insurance:\s*(.+?)(?:\s{2,}|$)")
    out["prescriber_name"] = _first(pages, r"Prescriber:\s*(.+?)(?:\s{2,}|$)")
    out["prescriber_npi"] = _first(pages, r"NPI:\s*(\d{10})")
    out["drug"] = _first(pages, r"Medication:\s*(.+)$")
    out["dose"] = _first(pages, r"Dose:\s*(.+)$")
    out["frequency"] = _first(pages, r"Frequency:\s*(.+)$")
    icd = _first(pages, r"ICD-?10:\s*([A-Z]\d{2}(?:\.[0-9A-Z]{1,4})?)", flags=0)
    out["icd10"] = [icd] if icd else []

    w = _first(pages, r"\b(?:Weight|Wt)[:\s]+(\d{2,3}(?:\.\d)?)\s*(kg|lbs?)\b")
    if w:
        num = float(re.search(r"(\d{2,3}(?:\.\d)?)", w["value"]).group(1))
        unit = re.search(r"\b(?:Weight|Wt)[:\s]+\d+(?:\.\d)?\s*(kg|lbs?)", w["quote"], re.I).group(1).lower()
        w["value"] = str(num if unit == "kg" else round(num / 2.20462, 1))
    out["weight_kg"] = w

    def keyword(pattern, value):
        hit = _line_with(pages, pattern)
        return _f(value, *hit) if hit else None

    # Keyword hits: any mention counts, which is exactly where this reader goes wrong.
    out["tb_screen"] = keyword(r"QuantiFERON|T-SPOT|IGRA|PPD|\bTB\b|tuberculosis", "negative")
    out["hbv_screen"] = keyword(r"HBsAg|Hep(?:atitis)? ?B|HBV", "negative")
    prior = keyword(r"\b(failed|tried|inadequate response)\b", "conventional therapy")
    out["prior_therapies"] = [prior] if prior else []
    out["dx_support"] = keyword(r"\bIgG\b|nerve conduction|\bEMG\b|\bNCS\b", "result")
    return out
