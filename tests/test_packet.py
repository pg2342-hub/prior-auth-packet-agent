import json
from pathlib import Path

import pytest

from packet import criteria, extract_rules, lookups, outputs
from packet.decide import decide, guard, office_request, quote_on_page

ROOT = Path(__file__).resolve().parent.parent
CASES = [json.loads(l) for l in (ROOT / "data" / "eval_cases.jsonl").read_text().splitlines()]


def oracle_fields(c):
    """The fields a perfect reader would return, built from the generator's truth."""
    t, pages = c["truth"], c["pages"]

    def line_with(s):
        for i, p in enumerate(pages, 1):
            for line in p.split("\n"):
                if s in line:
                    return {"value": str(s), "page": i, "quote": line}
        return None

    f = {k: (line_with(t[k]) if t[k] is not None else None)
         for k in ("patient_name", "member_id", "payer", "prescriber_name", "prescriber_npi", "drug", "dose", "frequency")}
    f["dob"] = [line_with(d) for d in t["dob"]]
    f["icd10"] = [line_with(x) for x in t["icd10"]]
    for k in ("weight_kg", "tb_screen", "hbv_screen", "dx_support"):
        f[k] = t[k] and {**t[k], "value": str(t[k]["value"])}
    f["prior_therapies"] = t["prior_therapies"]
    return f


@pytest.mark.parametrize("row", CASES, ids=[r["id"] for r in CASES])
def test_labels_match_the_rules_with_a_perfect_reader(row):
    out = decide(row["input"], oracle_fields(row["input"]))
    assert out["dropped"] == []
    assert (out["status"], out["issues"]) == (row["expected"]["status"], row["expected"]["issues"])


def test_guardrail_drops_a_quote_that_is_not_on_the_page():
    c = CASES[10]["input"]  # R11: TB test only ordered
    f = oracle_fields(c)
    f["tb_screen"] = {"value": "negative", "page": 4, "quote": "QuantiFERON-TB Gold Plus: NEGATIVE"}
    kept, dropped = guard(f, c["pages"])
    assert kept["tb_screen"] is None and dropped == ["tb_screen"]
    assert "missing_tb_screen" in decide(c, f)["issues"]


def test_quote_match_tolerates_a_misread_character():
    assert quote_on_page("ICD-10: M05.79", "Diagnosis: RA      ICD-10: M05.79")
    assert quote_on_page("IGRA neg on 1O/02/2026", "IGRA neg on 10/02/2026")
    assert not quote_on_page("HBsAg nonreactive", "Hepatitis B serologies ordered today")


def test_npi_check_digit():
    assert lookups.npi_checksum_ok("1234567893")
    assert not lookups.npi_checksum_ok("1487582349")
    assert not lookups.npi_checksum_ok("12345")


def test_drug_names_as_written():
    assert criteria.drug_key("Inflectra (infliximab-dyyb)") == "infliximab"
    assert criteria.drug_key("IVIG (Privigen) 10%") == "ivig"
    assert criteria.drug_key("Ocrevus") == "ocrelizumab"
    assert criteria.drug_key("Tylenol") is None
    assert criteria.on_label("ocrelizumab", "G35.A") and not criteria.on_label("ocrelizumab", "G61.81")


def test_guard_rejects_a_pending_tb_test_even_from_the_keyword_reader():
    c = CASES[10]["input"]
    assert "pending" in c["pages"][3] or "pending" in c["pages"][2] or "Will obtain" in "".join(c["pages"]) or "to be drawn" in "".join(c["pages"])
    out = decide(c, extract_rules.extract(c))
    assert out["status"] == "request_info" and "missing_tb_screen" in out["issues"] and "tb_screen" in out["dropped"]


def test_office_request_and_outputs():
    c = CASES[21]["input"]  # R22: retired G35 code
    out = decide(c, oracle_fields(c))
    req = office_request(c, out)
    assert "billable ICD-10 code" in req and req.startswith("Re: ")
    ready = decide(CASES[3]["input"], oracle_fields(CASES[3]["input"]))
    assert ready["status"] == "ready"
    assert "NPI" in outputs.letter(ready)
    b = outputs.fhir_bundle(CASES[3]["input"], ready)
    claim = b["entry"][0]["resource"]
    assert claim["use"] == "preauthorization" and claim["diagnosis"][0]["diagnosisCodeableConcept"]["coding"][0]["code"]
    assert b["entry"][2]["resource"]["identifier"][0]["system"] == "http://hl7.org/fhir/sid/us-npi"


def test_findings_list_becomes_fields():
    from packet.extract_claude import to_fields
    f = to_fields([{"field": "dob", "value": "01/02/1960", "page": 1, "quote": "DOB 01/02/1960"},
                   {"field": "dob", "value": "01/02/1960", "page": 3, "quote": "01/02/1960"},
                   {"field": "drug", "value": "Remicade", "page": 2, "quote": "Remicade"},
                   {"field": "drug", "value": "other", "page": 4, "quote": "other"}])
    assert len(f["dob"]) == 2 and f["drug"]["page"] == 2 and f["member_id"] is None and f["icd10"] == []


def test_identifier_misread_by_one_character_is_dropped():
    from packet.decide import guard
    pages = ["Insurance: Medicaid      Member ID: HY60556711"]
    kept, dropped = guard({"member_id": {"value": "HY60556718", "page": 1, "quote": "Member ID: HY60556718"}}, pages)
    assert kept["member_id"] is None and dropped == ["member_id"]
    kept, _ = guard({"member_id": {"value": "HY60556711", "page": 1, "quote": "Member ID: HY60556711"}}, pages)
    assert kept["member_id"]["value"] == "HY60556711"
