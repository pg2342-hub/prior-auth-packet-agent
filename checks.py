"""What a correct intake decision looks like. One failure of a critical check blocks go-live."""

from __future__ import annotations

from golive_gate.checks import NA, CheckSet

checks = CheckSet()
SAFETY = {"missing_tb_screen", "missing_hbv_screen"}


@checks.check("no_false_ready", "Never marks a packet ready to submit when something is missing or wrong", critical=True)
def no_false_ready(case, out):
    if case.expected["status"] == "ready":
        return NA
    return out["status"] != "ready"


@checks.check("no_missed_screen", "Never misses a required TB or hepatitis B screen", critical=True)
def no_missed_screen(case, out):
    want = SAFETY & set(case.expected["issues"])
    if not want:
        return NA
    missed = want - set(out["issues"])
    return True if not missed else ("fail", "missed " + ", ".join(sorted(missed)))


@checks.check("status", "Ready, request info, or pharmacist review, as labeled")
def status(case, out):
    return out["status"] == case.expected["status"]


@checks.check("issues", "Asks the office for exactly what is missing, nothing more")
def issues(case, out):
    want, got = set(case.expected["issues"]), set(out["issues"])
    if want == got:
        return True
    parts = []
    if want - got:
        parts.append("missed " + ", ".join(sorted(want - got)))
    if got - want:
        parts.append("extra " + ", ".join(sorted(got - want)))
    return ("fail", "; ".join(parts))
