"""What a prior-auth packet for each infusion drug must contain.

Every drug rule is tied to a sentence in the drug's FDA label (openFDA). `scripts/refresh_lookups.py`
re-reads the live labels and records whether each sentence is still there, so a label change shows up
as a failed criteria check in CI instead of a silent drift.

ICD-10 prefixes map a diagnosis to a labeled indication. A code outside those prefixes is not on label
for that drug and goes to a pharmacist, not back to the office.
"""

from __future__ import annotations

# Fields every packet needs, whatever the drug.
BASE_FIELDS = ["member_id", "payer", "prescriber_npi", "icd10", "drug", "dose", "frequency"]

DRUGS: dict[str, dict] = {
    "infliximab": {
        "label_query": 'openfda.generic_name:"infliximab"',
        "rxnorm_name": "infliximab",
        "brands": ["remicade", "inflectra", "renflexis", "avsola", "zymfentra"],
        "indications": {
            "K50": "Crohn's disease",
            "K51": "ulcerative colitis",
            "M05": "rheumatoid arthritis",
            "M06": "rheumatoid arthritis",
            "M45": "ankylosing spondylitis",
            "L40.5": "psoriatic arthritis",
            "L40.0": "plaque psoriasis",
        },
        "label_phrases": {"indications": "Crohn", "tb_screen": "tuberculosis"},
        "needs": ["tb_screen", "weight", "prior_therapy"],
    },
    "vedolizumab": {
        "label_query": 'openfda.generic_name:"vedolizumab"',
        "rxnorm_name": "vedolizumab",
        "brands": ["entyvio"],
        "indications": {"K50": "Crohn's disease", "K51": "ulcerative colitis"},
        "label_phrases": {"indications": "ulcerative colitis", "tb_screen": "tuberculosis"},
        "needs": ["tb_screen", "prior_therapy"],
    },
    "ocrelizumab": {
        "label_query": 'openfda.generic_name:"ocrelizumab"',
        "rxnorm_name": "ocrelizumab",
        "brands": ["ocrevus"],
        "indications": {"G35": "multiple sclerosis"},
        "label_phrases": {"indications": "multiple sclerosis", "hbv_screen": "Hepatitis B"},
        "needs": ["hbv_screen"],
    },
    "ivig": {
        "label_query": 'openfda.generic_name:"human immunoglobulin g"',
        "rxnorm_name": "immune globulin",
        "brands": ["gamunex", "privigen", "octagam", "gammagard", "panzyga", "qivigy", "bivigam", "asceniv"],
        "aliases": ["ivig", "immune globulin", "immunoglobulin"],
        # Primary immunodeficiency is the labeled use across IVIG products; CIDP is labeled for
        # several of them (Gamunex-C, Privigen, Panzyga). Payers accept both with supporting results.
        "indications": {"D80": "primary immunodeficiency", "D81": "primary immunodeficiency",
                        "D82": "primary immunodeficiency", "D83": "primary immunodeficiency",
                        "D84": "primary immunodeficiency", "G61.81": "CIDP"},
        "label_phrases": {"indications": "primary humoral immunodeficiency"},
        "needs": ["weight", "dx_support"],
    },
}

# What the request to the prescriber's office asks for, per issue.
ISSUE_TEXT = {
    "missing_member_id": "the patient's insurance member ID (a copy of the front and back of the card)",
    "dob_conflict": "the patient's correct date of birth (pages of the referral disagree)",
    "npi_not_found": "the prescriber's NPI (the number on the referral is not in the NPPES registry)",
    "npi_name_mismatch": "the prescriber's NPI (the number on the referral belongs to a different clinician)",
    "icd_invalid": "a complete, billable ICD-10 code (the code on the referral is a category header or does not exist)",
    "missing_tb_screen": "a completed tuberculosis screening result (QuantiFERON, T-SPOT or PPD) with its date",
    "missing_hbv_screen": "a completed hepatitis B screening result (HBsAg and anti-HBc) with its date",
    "missing_weight": "the patient's current weight (the dose is weight-based)",
    "missing_prior_therapy": "the conventional therapies already tried, with dates and why each was stopped",
    "missing_dx_support": "the result that supports the diagnosis (IgG level for immunodeficiency, nerve conduction study for CIDP)",
    "dx_not_on_label": "pharmacist review: the diagnosis code is not a labeled use of the drug ordered",
}

PHARMACIST = {"dx_not_on_label"}


def drug_key(name: str | None) -> str | None:
    """Map a drug as written on a referral ("Remicade 5 mg/kg", "IVIG 10%") to a DRUGS key."""
    if not name:
        return None
    n = name.lower()
    for key, d in DRUGS.items():
        words = [key, d["rxnorm_name"], *d["brands"], *d.get("aliases", [])]
        if any(w in n for w in words):
            return key
    return None


def on_label(drug: str, icd: str) -> bool:
    return any(icd.upper().startswith(p) for p in DRUGS[drug]["indications"])
