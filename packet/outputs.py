"""What the intake specialist gets for a packet: the PA form fields, a draft letter of medical necessity,
and a FHIR bundle shaped like a Da Vinci PAS prior-auth request (Claim with use = preauthorization).

Everything here is filled from guarded fields only, so every value traces back to a quote on a page.
The letter is a template, not model prose: the prescriber reviews and signs it.
"""

from __future__ import annotations

from packet import criteria


def _v(f: dict, k: str, default: str = "") -> str:
    x = f.get(k)
    return x["value"] if x else default


def pa_form(out: dict) -> dict:
    f = out["fields"]
    reg = out["checks"].get("nppes", {})
    codes = [x["value"] for x in f.get("icd10") or []]
    icd = out["checks"].get("icd10", {})
    return {
        "patient": _v(f, "patient_name"), "date_of_birth": (f.get("dob") or [{}])[0].get("value", ""),
        "payer": _v(f, "payer"), "member_id": _v(f, "member_id"),
        "prescriber": _v(f, "prescriber_name"), "npi": reg.get("npi", ""),
        "npi_registry": (f"{reg.get('first', '').title()} {reg.get('last', '').title()}, {reg.get('credential', '')}"
                         if reg.get("found") else "not found"),
        "drug": _v(f, "drug"), "dose": _v(f, "dose"), "frequency": _v(f, "frequency"),
        "diagnosis": [{"code": c, "description": icd.get(c.upper(), {}).get("description", "")} for c in codes],
        "weight_kg": _v(f, "weight_kg"),
        "tb_screen": _v(f, "tb_screen"), "hbv_screen": _v(f, "hbv_screen"),
        "prior_therapies": [x["value"] for x in f.get("prior_therapies") or []],
        "diagnosis_support": _v(f, "dx_support"),
        "sources": {k: {"page": v["page"], "quote": v["quote"]} for k, v in f.items() if isinstance(v, dict)},
    }


def letter(out: dict) -> str:
    form = pa_form(out)
    drug = out["checks"].get("drug")
    dx = "; ".join(f"{d['description'] or d['code']} ({d['code']})" for d in form["diagnosis"])
    parts = [f"Re: {form['patient']}, DOB {form['date_of_birth']}, member ID {form['member_id']}",
             f"I am requesting authorization of {form['drug']}, {form['dose']}, {form['frequency']}, for {dx}."]
    if form["prior_therapies"]:
        parts.append("The patient has already tried " + ", ".join(form["prior_therapies"])
                     + " without adequate response or with intolerance, as documented in the enclosed clinic note.")
    if form["diagnosis_support"]:
        parts.append(f"The diagnosis is supported by {form['diagnosis_support']} (enclosed).")
    screens = [s for s in (f"tuberculosis screening {form['tb_screen']}" if form["tb_screen"] else "",
                           f"hepatitis B screening {form['hbv_screen']}" if form["hbv_screen"] else "") if s]
    if screens:
        parts.append("Required pre-treatment screening is complete: " + " and ".join(screens) + ".")
    if drug and form["weight_kg"]:
        parts.append(f"Current weight is {form['weight_kg']} kg for weight-based dosing.")
    use = ", ".join(sorted({v for k, v in criteria.DRUGS[drug]["indications"].items()
                            if any(d["code"].upper().startswith(k) for d in form["diagnosis"])})) if drug else ""
    if use:
        parts.append(f"This is a labeled use of the drug ({use}).")
    parts.append("Please contact my office with any questions.")
    parts.append(f"{form['prescriber']}, NPI {form['npi']}")
    return "\n\n".join(parts)


def fhir_bundle(case: dict, out: dict) -> dict:
    """A minimal PAS-shaped request bundle. Not validated against the full IG profiles."""
    form = pa_form(out)
    pid, prid, cid = f"pat-{case['id']}", f"prac-{form['npi'] or 'unknown'}", f"cov-{case['id']}"
    name = form["patient"].split()
    return {
        "resourceType": "Bundle", "type": "collection",
        "entry": [
            {"resource": {"resourceType": "Claim", "id": f"claim-{case['id']}", "status": "active", "use": "preauthorization",
                          "type": {"coding": [{"system": "http://terminology.hl7.org/CodeSystem/claim-type", "code": "professional"}]},
                          "patient": {"reference": f"Patient/{pid}"}, "provider": {"reference": f"Practitioner/{prid}"},
                          "priority": {"coding": [{"code": "normal"}]},
                          "insurance": [{"sequence": 1, "focal": True, "coverage": {"reference": f"Coverage/{cid}"}}],
                          "diagnosis": [{"sequence": i + 1, "diagnosisCodeableConcept": {"coding": [
                              {"system": "http://hl7.org/fhir/sid/icd-10-cm", "code": d["code"], "display": d["description"]}]}}
                              for i, d in enumerate(form["diagnosis"])],
                          "item": [{"sequence": 1, "productOrService": {"text": form["drug"]},
                                    "quantity": {"unit": form["dose"]}}]}},
            {"resource": {"resourceType": "Patient", "id": pid, "name": [{"given": name[:-1], "family": name[-1] if name else ""}],
                          "birthDate": _iso(form["date_of_birth"])}},
            {"resource": {"resourceType": "Practitioner", "id": prid, "identifier": [
                {"system": "http://hl7.org/fhir/sid/us-npi", "value": form["npi"]}]}},
            {"resource": {"resourceType": "Coverage", "id": cid, "status": "active", "beneficiary": {"reference": f"Patient/{pid}"},
                          "subscriberId": form["member_id"], "payor": [{"display": form["payer"]}]}},
        ],
    }


def _iso(us_date: str) -> str:
    try:
        m, d, y = us_date.split("/")
        return f"{y}-{int(m):02d}-{int(d):02d}"
    except ValueError:
        return ""
