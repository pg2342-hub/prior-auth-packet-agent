"""Score the 90-referral week for each setup and write the intake dashboard data.

    python scripts/score_week.py      # reads runs/claude/week.jsonl if recorded

Writes runs/week_summary.json: per setup, packets ready on arrival, requests to offices by reason,
pharmacist reviews, problems caught and missed against the labels, screens missed, cost and time
per referral, split by site, drug and day. Also writes runs/samples.json (form, letter, office
request and FHIR bundle for two eval referrals) for the demo page.
"""

from __future__ import annotations

import json
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from packet import extract_rules, outputs  # noqa: E402
from packet.decide import decide, office_request  # noqa: E402

SAFETY = {"missing_tb_screen", "missing_hbv_screen"}


def load(name):
    return [json.loads(l) for l in (ROOT / name).read_text(encoding="utf-8").splitlines()]


def score(rows, decisions, usage=None):
    s = {"n": len(rows), "ready": 0, "request_info": 0, "pharmacist_review": 0, "reasons": Counter(),
         "caught": 0, "missed": 0, "false_hold": 0, "exact": 0, "screens_missed": 0,
         "by_site": defaultdict(Counter), "by_drug": defaultdict(Counter), "by_day": defaultdict(Counter)}
    for r in rows:
        c, exp, out = r["input"], r["expected"], decisions[r["id"]]
        s[out["status"]] += 1
        s["reasons"].update(out["issues"])
        bad, flagged = exp["status"] != "ready", out["status"] != "ready"
        s["caught"] += bad and flagged
        s["missed"] += bad and not flagged
        s["false_hold"] += (not bad) and flagged
        s["exact"] += out["status"] == exp["status"] and out["issues"] == exp["issues"]
        s["screens_missed"] += len((SAFETY & set(exp["issues"])) - set(out["issues"]))
        for key, val in (("by_site", c["site"]), ("by_drug", c["drug"]), ("by_day", c["day"])):
            s[key][val][out["status"]] += 1
    s["truth_not_ready"] = sum(r["expected"]["status"] != "ready" for r in rows)
    if usage:
        lat = [u["latency_s"] for u in usage.values() if u.get("latency_s")]
        s["cost_usd"] = round(sum(u["cost_usd"] for u in usage.values()), 3)
        s["cost_per_referral"] = round(s["cost_usd"] / len(rows), 4)
        s["latency_median_s"] = round(statistics.median(lat), 1) if lat else None
        s["latency_p90_s"] = round(sorted(lat)[int(0.9 * (len(lat) - 1))], 1) if lat else None
        s["errors"] = sum(1 for u in usage.values() if u.get("error"))
    for k in ("reasons", "by_site", "by_drug", "by_day"):
        s[k] = {a: dict(b) if isinstance(b, Counter) else b for a, b in dict(s[k]).items()}
    return s


def main():
    week = load("data/week.jsonl")
    summary = {"truth": {"n": len(week), "ready": sum(r["expected"]["status"] == "ready" for r in week),
                         "reasons": dict(Counter(i for r in week for i in r["expected"]["issues"]))}}
    summary["rules"] = score(week, {r["id"]: decide(r["input"], extract_rules.extract(r["input"])) for r in week})
    rec = ROOT / "runs" / "claude" / "week.jsonl"
    if rec.exists():
        got = {x["id"]: x for x in load("runs/claude/week.jsonl")}
        dec = {r["id"]: decide(r["input"], got[r["id"]]["fields"]) for r in week}
        summary["claude"] = score(week, dec, {k: {**v["usage"], "error": v.get("error")} for k, v in got.items()})
    (ROOT / "runs").mkdir(exist_ok=True)
    (ROOT / "runs" / "week_summary.json").write_text(json.dumps(summary, indent=1) + "\n", encoding="utf-8")

    # samples for the demo: one packet ready to submit, one that goes back to the office
    cases = {r["id"]: r["input"] for r in load("data/eval_cases.jsonl")}
    run1 = ROOT / "runs" / "claude" / "eval_run1.jsonl"
    fields = {x["id"]: x["fields"] for x in load("runs/claude/eval_run1.jsonl")} if run1.exists() else None
    samples = {}
    for cid in ("R04", "R11", "R22"):
        c = cases[cid]
        f = fields[cid] if fields else extract_rules.extract(c)
        out = decide(c, f)
        samples[cid] = {"source": "claude run 1" if fields else "rules (no Claude run recorded yet)",
                        "status": out["status"], "issues": out["issues"], "form": outputs.pa_form(out),
                        "letter": outputs.letter(out) if out["status"] == "ready" else "",
                        "office_request": office_request(c, out), "fhir": outputs.fhir_bundle(c, out),
                        "checks": out["checks"]}
    (ROOT / "runs" / "samples.json").write_text(json.dumps(samples, indent=1) + "\n", encoding="utf-8")
    for k in ("rules", "claude"):
        if k in summary:
            s = summary[k]
            print(f"{k}: ready {s['ready']}, request {s['request_info']}, pharmacist {s['pharmacist_review']}, "
                  f"caught {s['caught']}/{s['truth_not_ready']}, missed {s['missed']}, false holds {s['false_hold']}, "
                  f"screens missed {s['screens_missed']}, exact {s['exact']}/{s['n']}")


if __name__ == "__main__":
    main()
