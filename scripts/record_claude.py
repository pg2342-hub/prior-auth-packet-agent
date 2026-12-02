"""Record live Claude reads: three runs of the 30 eval referrals and one run of the 90-referral week.

    ANTHROPIC_API_KEY=... python scripts/record_claude.py [--eval-runs 3] [--skip-week]

Renders the faxed PDFs first if data/pdf/ is empty. Writes runs/claude/eval_run{k}.jsonl and
runs/claude/week.jsonl (fields + usage per referral).
"""

from __future__ import annotations

import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
import anthropic  # noqa: E402

from fax import render  # noqa: E402
from packet.extract_claude import extract  # noqa: E402

OUT = ROOT / "runs" / "claude"
PDF = ROOT / "data" / "pdf"


def record(rows: list[dict], path: Path, client) -> None:
    def one(r):
        err = ""
        for _ in range(3):
            try:
                fields, usage = extract(PDF / f"{r['id']}.pdf", client)
                return {"id": r["id"], "fields": fields, "usage": usage}
            except Exception as exc:  # retried, then recorded as an error
                err = f"{type(exc).__name__}: {exc}"
        empty = {k: ([] if k in ("dob", "icd10", "prior_therapies") else None) for k in
                 ("patient_name", "dob", "member_id", "payer", "prescriber_name", "prescriber_npi", "drug", "dose",
                  "frequency", "icd10", "weight_kg", "tb_screen", "hbv_screen", "prior_therapies", "dx_support")}
        return {"id": r["id"], "fields": empty, "usage": {"cost_usd": 0, "latency_s": 0}, "error": err}

    probe = one(rows[0])  # fail fast: one call first, so a setup error costs one request, not hundreds
    if "error" in probe:
        sys.exit(f"First read failed, stopping before the rest: {probe['error']}")
    with ThreadPoolExecutor(max_workers=6) as pool:
        res = [probe] + list(pool.map(one, rows[1:]))
    path.write_text("".join(json.dumps(x) + "\n" for x in res), encoding="utf-8")
    cost = sum(x["usage"]["cost_usd"] for x in res)
    errs = [x for x in res if "error" in x]
    print(f"{path.name}: {len(res)} referrals, ${cost:.3f}, errors {len(errs)}")
    for x in errs[:5]:
        print(f"  {x['id']}: {x['error'][:300]}")
    if len(errs) > len(res) // 10:
        sys.exit(f"Too many failed reads in {path.name}; not grading a broken run")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--eval-runs", type=int, default=3)
    ap.add_argument("--skip-week", action="store_true")
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    cases = [json.loads(l)["input"] for l in (ROOT / "data" / "eval_cases.jsonl").read_text().splitlines()]
    week = [json.loads(l)["input"] for l in (ROOT / "data" / "week.jsonl").read_text().splitlines()]
    for c in cases + week:
        if not (PDF / f"{c['id']}.pdf").exists():
            render(c, PDF / f"{c['id']}.pdf")
    client = anthropic.Anthropic()
    for k in range(1, a.eval_runs + 1):
        record(cases, OUT / f"eval_run{k}.jsonl", client)
    if not a.skip_week:
        record(week, OUT / "week.jsonl", client)
