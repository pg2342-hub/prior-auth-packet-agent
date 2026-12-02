"""Setups graded by golive-gate. Each takes one faxed referral and returns the intake decision.

rules          template-and-keyword reader over OCR text (the baseline)
claude_agent   Claude reads the fax page images (live; needs ANTHROPIC_API_KEY and data/pdf/)
claude_replay  the recorded Claude reads in runs/claude, graded offline in CI
Every setup goes through packet.decide, so the evidence guardrail, the API checks and the rules are shared.
"""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

from golive_gate.runner import Response

from packet import extract_rules
from packet.decide import decide

ROOT = Path(__file__).resolve().parent
RUNS = ROOT / "runs" / "claude"


def _slim(out: dict) -> dict:
    return {"status": out["status"], "issues": out["issues"], "dropped": out["dropped"]}


def rules(case: dict) -> dict:
    return _slim(decide(case, extract_rules.extract(case)))


def claude_agent(case: dict):
    from packet.extract_claude import extract

    fields, usage = extract(ROOT / "data" / "pdf" / f"{case['id']}.pdf")
    out = _slim(decide(case, fields))
    out["usage"] = usage
    return Response(output=out, cost_usd=usage["cost_usd"])


_calls: dict[str, int] = defaultdict(int)


def _recorded(run: int) -> dict:
    path = RUNS / f"eval_run{run}.jsonl"
    return {r["id"]: r for r in map(json.loads, path.read_text(encoding="utf-8").splitlines())}


def claude_replay(case: dict):
    """Run k of a case uses the k-th recorded run, so three golive runs replay three live runs."""
    _calls[case["id"]] += 1
    rec = _recorded(_calls[case["id"]])[case["id"]]
    out = _slim(decide(case, rec["fields"]))
    out["usage"] = rec["usage"]
    return Response(output=out, cost_usd=rec["usage"]["cost_usd"])
