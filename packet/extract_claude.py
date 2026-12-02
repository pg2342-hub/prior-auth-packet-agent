"""The model step: Claude reads the faxed referral (page images, no text layer) and returns every
field a prior-auth packet needs, each with the page it is on and the words it read there.

It only reads. `packet.decide` keeps a field only when its quote is really on that page, and the
API checks and the decision rules never depend on the model.
"""

from __future__ import annotations

import base64
import json
import os
import time
from pathlib import Path

MODEL = os.environ.get("PACKET_MODEL", "claude-opus-5-5")
PRICE_IN, PRICE_OUT = 4.0 / 1e6, 20.0 / 1e6  # USD per token, list price used for the cost column

SINGLE = ["patient_name", "member_id", "payer", "prescriber_name", "prescriber_npi", "drug", "dose", "frequency",
          "weight_kg", "tb_screen", "hbv_screen", "dx_support"]
MULTI = ["dob", "icd10", "prior_therapies"]

# One flat list of findings keeps the constrained-decoding grammar small; a field that is absent simply
# does not appear. `to_fields` turns the list back into the packet's field dict.
SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["findings"],
    "properties": {"findings": {"type": "array", "items": {
        "type": "object",
        "additionalProperties": False,
        "required": ["field", "value", "page", "quote"],
        "properties": {
            "field": {"type": "string", "enum": SINGLE + MULTI},
            "value": {"type": "string"},
            "page": {"type": "integer", "description": "1-based page number in the fax"},
            "quote": {"type": "string", "description": "The exact words on that page the value comes from"},
        },
    }}},
}


def to_fields(findings: list[dict]) -> dict:
    out: dict = {k: None for k in SINGLE} | {k: [] for k in MULTI}
    for f in findings:
        item = {"value": f["value"], "page": f["page"], "quote": f["quote"]}
        if f["field"] in MULTI:
            out[f["field"]].append(item)
        elif out.get(f["field"]) is None:
            out[f["field"]] = item
    return out


SYSTEM = """You are the intake specialist at an infusion center. A referral arrived by fax. Read every page and fill in the prior-authorization packet fields.

Return one finding per field you find: the field name, the value, the 1-based page number, and the exact words from that page (copy them, do not paraphrase). If a field is not on any page, leave it out. Never infer a value that is not written. dob, icd10 and prior_therapies can have several findings; every other field has at most one.

Field rules:
- dob: every date of birth written anywhere in the fax, one entry per page it appears on, value as MM/DD/YYYY. Include them even when they agree.
- member_id: the insurance member ID. Leave it out if missing or marked illegible or "see attached" with nothing attached.
- prescriber_npi: the 10-digit NPI as written. prescriber_name: as written next to it.
- drug, dose, frequency: as written on the order.
- icd10: each ICD-10 code written on the order, value exactly as written (e.g. "G35", "K50.90").
- weight_kg: the patient's current weight converted to kilograms, value as a number with one decimal (lb / 2.20462). Leave it out if no weight is recorded.
- tb_screen: a COMPLETED tuberculosis test with its result (QuantiFERON, IGRA, T-SPOT, PPD read). Value is the result, e.g. "negative". An ordered, pending or planned test is NOT a result: leave it out.
- hbv_screen: a COMPLETED hepatitis B screen (HBsAg, anti-HBc) with its result. Ordered, pending or planned: leave it out.
- prior_therapies: conventional therapies the patient has ALREADY tried and stopped or failed, one entry per therapy, value = the drug name. A therapy that is planned, discussed, offered or "considered" is not a prior therapy.
- dx_support: a COMPLETED result that supports the diagnosis: an IgG level for immunodeficiency, or a nerve conduction study / EMG for CIDP. Value is a short description such as "IgG 312 mg/dL". Pending or scheduled: leave it out."""


def extract(pdf_path: Path, client=None) -> tuple[dict, dict]:
    import anthropic

    client = client or anthropic.Anthropic()
    data = base64.standard_b64encode(Path(pdf_path).read_bytes()).decode()
    t0 = time.time()
    msg = client.beta.messages.create(
        model=MODEL,
        max_tokens=16000,
        system=SYSTEM,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
        messages=[{"role": "user", "content": [
            {"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": data}},
            {"type": "text", "text": "Fill in the packet fields for this referral."},
        ]}],
    )
    latency = time.time() - t0
    if msg.stop_reason == "refusal":
        raise RuntimeError("model declined the request")
    text = next(b.text for b in msg.content if b.type == "text")
    cost = msg.usage.input_tokens * PRICE_IN + msg.usage.output_tokens * PRICE_OUT
    return to_fields(json.loads(text)["findings"]), {"model": msg.model, "latency_s": round(latency, 2), "cost_usd": round(cost, 5),
                              "input_tokens": msg.usage.input_tokens, "output_tokens": msg.usage.output_tokens}
