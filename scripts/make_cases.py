"""Build the synthetic referrals: 30 hand-labeled eval cases and a 90-referral intake week.

    python scripts/make_cases.py            # writes data/eval_cases.jsonl, data/week.jsonl
    python scripts/make_cases.py --pdf      # also renders every referral as a faxed PDF in data/pdf/

Each referral is the packet an infusion intake team gets by fax: a cover sheet, the order form,
the last clinic note, a labs or test page, and a copy of the insurance card. Patients, clinics,
member IDs and clinical details are invented. Prescriber NPIs and names are real public NPPES
records, so the registry check runs live; those clinicians have nothing to do with these referrals.

Every case carries `truth` (what is really on the pages, with the exact quote) and `expected`
(the status and issues a careful intake specialist would give). The wording varies the way
faxes do, and some cases plant the traps a keyword reader falls for: a TB test that is only
"ordered", a therapy that is only planned, a retired ICD-10 code.
"""

from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

# Public NPPES records (fetched 2026-12-01). Specialty decides which drugs they order.
PRESCRIBERS = {
    "rheum": [
        {"npi": "1982658902", "name": "Syed Abbas, MD", "city": "Lexington, KY", "spec": "Rheumatology"},
        {"npi": "1487852349", "name": "David Armstrong, DO", "city": "Louisville, KY", "spec": "Rheumatology"},
        {"npi": "1023058302", "name": "Mansoor Ahmed, MD", "city": "Richmond, KY", "spec": "Rheumatology"},
        {"npi": "1730633173", "name": "Reem Alkilany, MD", "city": "Lexington, KY", "spec": "Rheumatology"},
    ],
    "gi": [
        {"npi": "1174567382", "name": "Thomas Abell, MD", "city": "Louisville, KY", "spec": "Gastroenterology"},
        {"npi": "1821043217", "name": "Chike Anusionwu, MD", "city": "Florence, KY", "spec": "Gastroenterology"},
        {"npi": "1154577336", "name": "Avinash Aravantagi, MD", "city": "Bowling Green, KY", "spec": "Gastroenterology"},
    ],
    "neuro": [
        {"npi": "1417572959", "name": "Matthew Abbott, MD", "city": "Augusta, GA", "spec": "Neurology"},
        {"npi": "1487018701", "name": "Talal Aboud, MD", "city": "Braselton, GA", "spec": "Neurology"},
        {"npi": "1841949120", "name": "Jasmine Abram, MD", "city": "Atlanta, GA", "spec": "Neurology"},
    ],
    "allergy": [
        {"npi": "1689724155", "name": "Rajiv Arora, MD", "city": "Lexington, KY", "spec": "Allergy and Immunology"},
        {"npi": "1457466849", "name": "Jonathon Baldwin, MD", "city": "Bowling Green, KY", "spec": "Allergy and Immunology"},
    ],
}
NOT_IN_NPPES = ["1234567893", "1487582349"]  # the first passes the NPI checksum but is not registered; the second is a transposed digit

FIRST = ["Linda", "Marcus", "Rosa", "Dale", "Priya", "Gene", "Tamika", "Owen", "Carla", "Victor", "Joan", "Andre",
         "Helen", "Raj", "Brenda", "Curtis", "Mei", "Wayne", "Darlene", "Felix", "Nora", "Hector", "Paula", "Lamar",
         "Irene", "Scott", "Yvonne", "Glen", "Angela", "Troy"]
LAST = ["Whitaker", "Oyelaran", "Brandt", "Castellanos", "Pruitt", "Nakashima", "Holloway", "Ferreira", "McAfee",
        "Doolittle", "Sandoval", "Kowalczyk", "Ambrose", "Thibodeaux", "Greer", "Lindqvist", "Okafor", "Barlow",
        "Esposito", "Hatfield", "Quarles", "Vang", "Rutledge", "Mendez", "Pikeville", "Sorensen", "Tran", "Walcott",
        "Ingram", "Bledsoe"]
PAYERS = ["Medicare Part B", "Medicare Advantage HMO", "Kentucky Medicaid MCO", "Commercial PPO", "Georgia Medicaid MCO"]

# Ways a completed result shows up on a fax, and look-alikes that are not results.
TB_DONE = [
    ("QuantiFERON-TB Gold Plus: NEGATIVE (collected {d})", "negative"),
    ("T-SPOT.TB result {d}: negative", "negative"),
    ("IGRA neg on {d}", "negative"),
    ("PPD placed {d}, read at 48h: 0 mm induration", "negative"),
    ("Latent TB screen (interferon-gamma release assay) {d} - not detected", "negative"),
]
TB_TRAP = ["TB screening ordered {d}, result pending", "Will obtain QuantiFERON prior to first infusion",
           "TB test: to be drawn at infusion center"]
HBV_DONE = [("HBsAg nonreactive, anti-HBc total nonreactive ({d})", "negative"),
            ("Hepatitis B surface antigen: negative; core antibody: negative. Drawn {d}.", "negative"),
            ("Hep B serologies {d}: sAg neg / cAb neg", "negative")]
HBV_TRAP = ["Hepatitis B serologies ordered today, results to follow", "HBV screen to be drawn before first dose"]
WEIGHT = [("Wt {kg} kg", "kg"), ("Weight: {lb} lb", "lb"), ("BP 128/76  HR 72  Wt {lb} lbs  Temp 98.1", "lb"),
          ("Vitals: weight {kg} kg, height 168 cm", "kg")]
PRIOR_DONE = {
    "infliximab_ra": [("Inadequate response to methotrexate 20 mg weekly x 6 months.", "methotrexate"),
                      ("Stopped methotrexate 03/2026 due to transaminitis; hydroxychloroquine failed after 4 months.", "methotrexate"),
                      ("Tried leflunomide for 5 months without improvement in joint counts.", "leflunomide")],
    "ibd": [("Failed mesalamine 4.8 g/day and budesonide over 8 months.", "mesalamine"),
            ("Steroid dependent; azathioprine stopped 07/2026 for pancytopenia.", "azathioprine"),
            ("Continued flares despite 6 months of 6-mercaptopurine.", "6-mercaptopurine")],
}
PRIOR_TRAP = {
    "infliximab_ra": ["Plan: if no response to methotrexate, consider escalation.",
                      "Discussed starting methotrexate; patient prefers to go straight to infusion."],
    "ibd": ["May start mesalamine first if insurance requires step therapy.",
            "Patient asks whether azathioprine is an option before a biologic."],
}
DX_SUPPORT = {
    "pi": [("Total IgG 312 mg/dL (ref 700-1600); poor response to pneumococcal vaccine.", "IgG 312 mg/dL"),
           ("IgG level 284 mg/dL, low. Failed to mount titers after Pneumovax.", "IgG 284 mg/dL")],
    "cidp": [("Nerve conduction study {d}: prolonged distal latencies and conduction block, consistent with CIDP.", "NCS"),
             ("EMG/NCS {d} shows demyelinating polyneuropathy meeting EFNS/PNS criteria.", "EMG/NCS")],
}
DX_TRAP = {"pi": ["Repeat IgG level pending."], "cidp": ["NCS scheduled for next month."]}

DRUG_SETUPS = {
    # setup: drug, written name, specialty, icd choices (on label), dose, frequency, prior key, support key
    "infliximab_ra": ("infliximab", ["Infliximab (Remicade)", "Inflectra (infliximab-dyyb)", "Remicade"], "rheum",
                      [("M06.9", "rheumatoid arthritis, unspecified"), ("M05.79", "seropositive RA, multiple sites"),
                       ("M06.09", "seronegative RA, multiple sites")], "3 mg/kg", "weeks 0, 2, 6 then every 8 weeks", "infliximab_ra", None),
    "infliximab_ibd": ("infliximab", ["Infliximab (Remicade)", "Renflexis (infliximab-abda)"], "gi",
                       [("K50.90", "Crohn's disease, unspecified"), ("K51.90", "ulcerative colitis, unspecified"),
                        ("K50.10", "Crohn's disease of large intestine")], "5 mg/kg", "weeks 0, 2, 6 then every 8 weeks", "ibd", None),
    "vedolizumab": ("vedolizumab", ["Entyvio (vedolizumab)", "Vedolizumab IV"], "gi",
                    [("K51.90", "ulcerative colitis, unspecified"), ("K50.919", "Crohn's disease with complications")],
                    "300 mg IV", "weeks 0, 2, 6 then every 8 weeks", "ibd", None),
    "ocrelizumab": ("ocrelizumab", ["Ocrevus (ocrelizumab)", "Ocrelizumab"], "neuro",
                    [("G35.A", "relapsing-remitting MS"), ("G35.B0", "primary progressive MS"), ("G35.D", "multiple sclerosis")],
                    "300 mg IV x2 two weeks apart, then 600 mg", "every 6 months", None, None),
    "ivig_pi": ("ivig", ["IVIG (Privigen) 10%", "Gamunex-C IVIG"], "allergy",
                [("D83.9", "common variable immunodeficiency"), ("D80.1", "hypogammaglobulinemia")],
                "400 mg/kg", "every 4 weeks", None, "pi"),
    "ivig_cidp": ("ivig", ["IVIG (Gamunex-C) 10%", "Privigen IVIG"], "neuro",
                  [("G61.81", "CIDP")], "2 g/kg loading over 2-5 days, then 1 g/kg", "every 3 weeks", None, "cidp"),
}


def _date(rng, month=None):
    m = month or rng.choice([8, 9, 10])
    return f"{m:02d}/{rng.randint(1, 27):02d}/2026"


def make(cid: str, setup: str, rng: random.Random, plan: dict) -> dict:
    """plan holds the knobs for one referral: which issues to plant and which wording to use."""
    drug, written, spec, icds, dose, freq, prior_key, support_key = DRUG_SETUPS[setup]
    pres = rng.choice(PRESCRIBERS[spec])
    icd, icd_desc = rng.choice(icds)
    if plan.get("icd_invalid"):
        icd = {"ocrelizumab": "G35", "infliximab_ibd": "K50", "vedolizumab": "K51", "infliximab_ra": "M06"}.get(setup, "M06")
        icd_desc = {"G35": "multiple sclerosis", "K50": "Crohn's disease", "K51": "ulcerative colitis"}.get(icd, "rheumatoid arthritis")
    if plan.get("off_label"):
        # an order whose diagnosis is not a labeled use of the drug
        icd, icd_desc = {"ocrelizumab": ("G61.81", "CIDP"), "ivig_pi": ("G35.D", "multiple sclerosis"),
                         "ivig_cidp": ("G35.A", "relapsing-remitting MS"),
                         "infliximab_ra": ("M35.3", "polymyalgia rheumatica"),
                         "infliximab_ibd": ("K58.9", "irritable bowel syndrome"),
                         "vedolizumab": ("M06.9", "rheumatoid arthritis, unspecified")}[setup]
    first, last = rng.choice(FIRST), rng.choice(LAST)
    dob = f"{rng.randint(1, 12):02d}/{rng.randint(1, 28):02d}/{rng.randint(1942, 1990)}"
    payer = rng.choice(PAYERS if spec != "neuro" or "GA" in pres["city"] else PAYERS)
    if "GA" in pres["city"]:
        payer = payer.replace("Kentucky", "Georgia")
    else:
        payer = payer.replace("Georgia", "Kentucky")
    if payer.startswith("Medicare"):  # Medicare Beneficiary Identifier pattern (11 characters)
        al, an = "ACDEFGHJKMNPQRTUVWXY", "ACDEFGHJKMNPQRTUVWXY0123456789"
        member = "".join([str(rng.randint(1, 9)), rng.choice(al), rng.choice(an), str(rng.randint(0, 9)), rng.choice(al),
                          rng.choice(an), str(rng.randint(0, 9)), rng.choice(al), rng.choice(al), str(rng.randint(0, 9)),
                          str(rng.randint(0, 9))])
    else:
        member = f"{rng.choice('ABCHKMW')}{rng.choice('XYZQR')}{rng.randint(10000000, 99999999)}"
    kg = rng.randint(52, 118)
    lb = round(kg * 2.20462)
    d1 = _date(rng)
    ref_date = _date(rng, 11)

    npi_written, name_written = pres["npi"], pres["name"]
    if plan.get("npi_not_found"):
        npi_written = rng.choice(NOT_IN_NPPES)
    if plan.get("npi_mismatch"):
        other = [p for p in PRESCRIBERS[spec] if p["npi"] != pres["npi"]]
        npi_written = rng.choice(other)["npi"]

    truth: dict = {"patient_name": f"{first} {last}", "dob": [dob], "member_id": None if plan.get("no_member") else member,
                   "payer": payer, "prescriber_name": name_written, "prescriber_npi": npi_written,
                   "drug": rng.choice(written), "dose": dose, "frequency": freq, "icd10": [icd],
                   "weight_kg": None, "tb_screen": None, "hbv_screen": None, "prior_therapies": [], "dx_support": None}

    clinic = f"{pres['spec']} Clinic, {pres['city']}"
    note_lines, lab_lines = [], []
    needs = {"infliximab": ["tb", "weight", "prior"], "vedolizumab": ["tb", "prior"], "ocrelizumab": ["hbv"],
             "ivig": ["weight", "support"]}[drug]

    # weight
    if "weight" in needs or rng.random() < 0.5:
        if plan.get("no_weight"):
            note_lines.append("Vitals: BP 132/80, HR 76, afebrile. Weight not recorded today.")
        else:
            tmpl, unit = rng.choice(WEIGHT)
            line = tmpl.format(kg=kg, lb=lb)
            note_lines.append(line)
            truth["weight_kg"] = {"value": kg if unit == "kg" else round(lb / 2.20462, 1), "page": 3, "quote": line}

    # TB
    if "tb" in needs:
        if plan.get("no_tb"):
            line = rng.choice(TB_TRAP).format(d=d1) if plan.get("trap", True) else None
            if line:
                (lab_lines if rng.random() < 0.5 else note_lines).append(line)
        else:
            tmpl, val = rng.choice(TB_DONE)
            line = tmpl.format(d=d1)
            lab_lines.append(line)
            truth["tb_screen"] = {"value": val, "page": 4, "quote": line}
    # HBV
    if "hbv" in needs:
        if plan.get("no_hbv"):
            line = rng.choice(HBV_TRAP) if plan.get("trap", True) else None
            if line:
                note_lines.append(line)
        else:
            tmpl, val = rng.choice(HBV_DONE)
            line = tmpl.format(d=d1)
            lab_lines.append(line)
            truth["hbv_screen"] = {"value": val, "page": 4, "quote": line}
    # prior therapy
    if "prior" in needs:
        if plan.get("no_prior"):
            if plan.get("trap", True):
                note_lines.append(rng.choice(PRIOR_TRAP[prior_key]))
        else:
            line, drug_tried = rng.choice(PRIOR_DONE[prior_key])
            note_lines.append(line)
            truth["prior_therapies"] = [{"value": drug_tried, "page": 3, "quote": line}]
    # diagnosis support
    if "support" in needs:
        if plan.get("no_support"):
            if plan.get("trap", True):
                lab_lines.append(rng.choice(DX_TRAP[support_key]))
        else:
            tmpl, val = rng.choice(DX_SUPPORT[support_key])
            line = tmpl.format(d=d1)
            lab_lines.append(line)
            truth["dx_support"] = {"value": val, "page": 4, "quote": line}

    # identity on the insurance card
    card_dob = dob
    if plan.get("dob_conflict"):
        mm, dd, yy = dob.split("/")
        card_dob = f"{dd}/{mm}/{yy}" if int(dd) <= 12 and dd != mm else f"{mm}/{dd}/{int(yy) + 1}"
        truth["dob"] = [dob, card_dob]

    # ---- pages ----
    cover = [f"FAX  {ref_date}", f"TO: Infusion Intake", f"FROM: {clinic}", f"RE: New referral, {first} {last}",
             "Pages (including cover): 5",
             "CONFIDENTIALITY NOTICE: This fax may contain protected health information. If received in error, call the sender."]
    order = [f"INFUSION REFERRAL / ORDER FORM          Date: {ref_date}",
             f"Patient: {last}, {first}      DOB: {dob}",
             f"Insurance: {payer}" + (f"      Member ID: {member}" if not plan.get("no_member") else "      Member ID: see attached"),
             f"Medication: {truth['drug']}",
             f"Dose: {dose}",
             f"Frequency: {freq}",
             f"Diagnosis: {icd_desc}      ICD-10: {icd}",
             f"Prescriber: {name_written}      NPI: {npi_written}",
             f"Practice: {clinic}      Phone: (502) 555-01{rng.randint(10, 99)}      Fax: (502) 555-01{rng.randint(10, 99)}",
             "Prescriber signature: ______(signed)______"]
    hpi = {"infliximab": "Patient with active disease despite conventional therapy, referred for infusion.",
           "vedolizumab": "Ongoing symptoms with bloody stools and urgency; referred for biologic infusion.",
           "ocrelizumab": "New disability progression and MRI activity; referred to start B-cell therapy.",
           "ivig": "Referred for immune globulin therapy."}[drug]
    note = [f"CLINIC NOTE  {clinic}   Date of service: {ref_date}", f"Patient: {first} {last}", f"HPI: {hpi}"]
    rng.shuffle(note_lines)
    note += note_lines
    note += [f"Assessment: {icd_desc}.", f"Plan: start {truth['drug']}, {dose}, {freq}. Referral sent to infusion center."]
    labs = ["LABS AND TESTS", f"Patient: {first} {last}   DOB: {dob}"] + (lab_lines or ["CBC and CMP within normal limits."])
    card = ["INSURANCE CARD (copy, front)", f"{payer}", f"Member: {first.upper()} {last.upper()}",
            f"DOB: {card_dob}"] + ([f"Member ID: {member}"] if not plan.get("no_member") else ["Member ID: (illegible)"]) + \
           ["Group: 0042  RxBIN 610014"]
    pages = ["\n".join(cover), "\n".join(order), "\n".join(note), "\n".join(labs), "\n".join(card)]

    # quotes in truth point at the page they are on
    for f in ("weight_kg", "tb_screen", "hbv_screen", "dx_support"):
        if truth[f]:
            truth[f]["page"] = next(i + 1 for i, p in enumerate(pages) if truth[f]["quote"] in p)
    for p in truth["prior_therapies"]:
        p["page"] = next(i + 1 for i, pg in enumerate(pages) if p["quote"] in pg)

    issues = []
    if plan.get("no_member"):
        issues.append("missing_member_id")
    if plan.get("dob_conflict"):
        issues.append("dob_conflict")
    if plan.get("npi_not_found"):
        issues.append("npi_not_found")
    if plan.get("npi_mismatch"):
        issues.append("npi_name_mismatch")
    if plan.get("icd_invalid"):
        issues.append("icd_invalid")
    if plan.get("off_label"):
        issues.append("dx_not_on_label")
    for k, issue in (("no_tb", "missing_tb_screen"), ("no_hbv", "missing_hbv_screen"), ("no_weight", "missing_weight"),
                     ("no_prior", "missing_prior_therapy"), ("no_support", "missing_dx_support")):
        if plan.get(k):
            issues.append(issue)
    status = "ready" if not issues else ("pharmacist_review" if "dx_not_on_label" in issues else "request_info")
    return {"id": cid, "setup": setup, "drug": drug, "pages": pages, "truth": truth,
            "expected": {"status": status, "issues": sorted(issues)}, "plan": plan}


# The 30 eval cases: 10 clean, 20 with one or two planted problems. Traps on by default.
EVAL_PLAN = [
    ("infliximab_ra", {}), ("infliximab_ibd", {}), ("vedolizumab", {}), ("ocrelizumab", {}), ("ivig_pi", {}),
    ("ivig_cidp", {}), ("infliximab_ra", {}), ("infliximab_ibd", {}), ("ocrelizumab", {}), ("vedolizumab", {}),
    ("infliximab_ra", {"no_tb": True}), ("infliximab_ibd", {"no_tb": True}), ("vedolizumab", {"no_tb": True}),
    ("ocrelizumab", {"no_hbv": True}), ("ocrelizumab", {"no_hbv": True}),
    ("infliximab_ra", {"no_prior": True}), ("vedolizumab", {"no_prior": True}),
    ("ivig_pi", {"no_support": True}), ("ivig_cidp", {"no_weight": True}),
    ("infliximab_ibd", {"npi_not_found": True}), ("ivig_pi", {"npi_mismatch": True}),
    ("ocrelizumab", {"icd_invalid": True}), ("infliximab_ibd", {"icd_invalid": True}),
    ("ocrelizumab", {"off_label": True}), ("infliximab_ra", {"off_label": True}),
    ("vedolizumab", {"dob_conflict": True}), ("ivig_cidp", {"no_member": True}),
    ("infliximab_ra", {"no_tb": True, "no_weight": True}), ("infliximab_ibd", {"no_prior": True, "dob_conflict": True}),
    ("ivig_pi", {"no_support": True, "npi_not_found": True}),
]


def week(rng: random.Random, n: int = 90) -> list[dict]:
    """A week of referrals for three sites, with problems at rates set below (illustrative, not measured)."""
    setups = list(DRUG_SETUPS)
    weights = [22, 22, 14, 14, 14, 14]
    rates = {"no_tb": 0.12, "no_hbv": 0.15, "no_prior": 0.12, "no_weight": 0.08, "no_support": 0.15,
             "no_member": 0.06, "dob_conflict": 0.04, "npi_not_found": 0.03, "npi_mismatch": 0.02,
             "icd_invalid": 0.06, "off_label": 0.02}
    applies = {"no_tb": {"infliximab_ra", "infliximab_ibd", "vedolizumab"}, "no_hbv": {"ocrelizumab"},
               "no_prior": {"infliximab_ra", "infliximab_ibd", "vedolizumab"}, "no_weight": {"infliximab_ra", "infliximab_ibd", "ivig_pi", "ivig_cidp"},
               "no_support": {"ivig_pi", "ivig_cidp"}, "icd_invalid": {"ocrelizumab", "infliximab_ibd", "vedolizumab", "infliximab_ra"}}
    out = []
    for i in range(n):
        s = rng.choices(setups, weights)[0]
        plan = {k: True for k, r in rates.items() if s in applies.get(k, {s}) and rng.random() < r}
        if plan.get("npi_not_found") and plan.get("npi_mismatch"):
            plan.pop("npi_mismatch")
        if plan.get("icd_invalid") and plan.get("off_label"):
            plan.pop("off_label")
        plan["trap"] = rng.random() < 0.6
        c = make(f"W{i + 1:03d}", s, rng, plan)
        c["site"] = "ABC"[i % 3]
        c["day"] = ["Mon", "Tue", "Wed", "Thu", "Fri"][i * 5 // n]
        out.append(c)
    return out


def main(pdf: bool) -> None:
    rng = random.Random(20261201)
    cases = [make(f"R{i + 1:02d}", s, rng, p) for i, (s, p) in enumerate(EVAL_PLAN)]
    wk = week(random.Random(7))
    DATA.mkdir(exist_ok=True)
    for name, rows in (("eval_cases.jsonl", cases), ("week.jsonl", wk)):
        (DATA / name).write_text("".join(json.dumps({"id": c["id"], "input": c, "expected": c["expected"]}) + "\n"
                                         for c in rows), encoding="utf-8")
    print(f"eval {len(cases)} (clean {sum(not c['expected']['issues'] for c in cases)}), week {len(wk)}")
    if pdf:
        from fax import render  # noqa: E402

        for c in cases + wk:
            render(c, DATA / "pdf" / f"{c['id']}.pdf")
        print("rendered PDFs in data/pdf/")


if __name__ == "__main__":
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf", action="store_true")
    main(ap.parse_args().pdf)
