"""Call every public API live and record the answers in data/lookups.json.

    LOOKUPS=live python scripts/refresh_lookups.py

Looks up every NPI, ICD-10 code and drug that appears in the eval cases and the week, plus the
FDA label for each drug, then checks that each label sentence a rule rests on is still in the
current label (data/label_check.json). Runs in GitHub Actions, where the APIs are reachable.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["LOOKUPS"] = "live"

from packet import criteria, lookups  # noqa: E402


def main() -> None:
    lookups._cache = {}  # start clean so the file holds only what the APIs return today
    rows = []
    for name in ("eval_cases.jsonl", "week.jsonl"):
        rows += [json.loads(l)["input"] for l in (ROOT / "data" / name).read_text().splitlines()]
    npis = sorted({r["truth"]["prescriber_npi"] for r in rows})
    codes = sorted({c for r in rows for c in r["truth"]["icd10"]})
    for npi in npis:
        if lookups.npi_checksum_ok(npi):
            lookups.nppes(npi)
    for code in codes:
        lookups.icd10(code)
    check = {}
    for key, d in criteria.DRUGS.items():
        lookups.rxnorm(d["rxnorm_name"])
        lab = lookups.label(key, d["label_query"])
        text = " ".join(lab.get("text", {}).values()).lower()
        check[key] = {"brand": lab.get("brand", ""), "set_id": lab.get("set_id", ""),
                      "effective_time": lab.get("effective_time", ""),
                      "phrases": {rule: phrase.lower() in text for rule, phrase in d["label_phrases"].items()}}
    lookups.save()
    (ROOT / "data" / "label_check.json").write_text(json.dumps(check, indent=1) + "\n", encoding="utf-8")
    print(f"NPIs {len(npis)}, ICD-10 codes {len(codes)}, labels {len(check)}")
    bad = [f"{k}:{r}" for k, v in check.items() for r, ok in v["phrases"].items() if not ok]
    if bad:
        print("Label sentences no longer found:", ", ".join(bad))
        sys.exit(1)


if __name__ == "__main__":
    main()
