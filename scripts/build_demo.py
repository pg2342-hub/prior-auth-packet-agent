"""Build docs/index.html from the golive reports, the week summary and the sample packets.

    python scripts/build_demo.py      # rerun after every recording
"""

from __future__ import annotations

import html
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

REPO = "prior-auth-packet-agent"
CSS = (ROOT / "scripts" / "starter_css.css").read_text()
CASES = [json.loads(l) for l in (ROOT / "data" / "eval_cases.jsonl").read_text().splitlines()]
SETUPS = [
    ("claude", "Claude reads the fax", "Claude reads the page images; rules and public APIs decide"),
    ("rules", "Template and keyword reader", "Labeled-field regexes and keyword hits over OCR text; same rules and APIs"),
]
SHORT = {"missing_member_id": "Member ID", "dob_conflict": "DOB conflict", "npi_not_found": "NPI not found",
         "npi_name_mismatch": "NPI belongs to someone else", "icd_invalid": "ICD-10 not billable",
         "missing_tb_screen": "TB screen", "missing_hbv_screen": "Hepatitis B screen", "missing_weight": "Weight",
         "missing_prior_therapy": "Prior therapy", "missing_dx_support": "Diagnosis support", "dx_not_on_label": "Not on label"}
STATUS = {"ready": "Ready to submit", "request_info": "Request to office", "pharmacist_review": "Pharmacist review"}
DRUG = {"infliximab": "Infliximab", "vedolizumab": "Vedolizumab", "ocrelizumab": "Ocrelizumab", "ivig": "IVIG"}
e = html.escape
ARIA = {"pass": "right", "fail": "wrong reasons", "crit": "critical miss"}
TAGS = {"pass": "right", "fail": "wrong reasons", "crit": "critical miss"}


def load(name):
    p = ROOT / "reports" / name / "results.json"
    return json.loads(p.read_text()) if p.exists() else None


def case_state(case):
    runs = case["runs"]
    if any({"no_false_ready", "no_missed_screen"} & set(r["failed_checks"]) for r in runs):
        return "crit"
    return "pass" if all(r["passed"] for r in runs) else "fail"


def issues_txt(issues):
    return ", ".join(SHORT[i] for i in issues) if issues else "Nothing missing"


def verdict_card(results):
    rows, n = [], len(CASES)
    for key, name, sub in SETUPS:
        r = results.get(key)
        if not r:
            rows.append(f'<div class="vrow"><div class="vwho"><b>{e(name)}</b><span>{e(sub)}</span></div>'
                        '<div class="ch">Live run not recorded yet.</div><div class="vscore"></div><span></span></div>')
            continue
        states = {c["id"]: case_state(c) for c in r["cases"]}
        cells = "".join(f'<a class="cell {states[c["id"]]}" href="#{c["id"]}" data-case="{c["id"]}" '
                        f'aria-label="{e(name)} {c["id"]} {ARIA[states[c["id"]]]}"></a>' for c in CASES)
        passed = sum(s == "pass" for s in states.values())
        crit = sum(s == "crit" for s in states.values())
        go = r["decision"] == "go"
        rows.append(f'<div class="vrow"><div class="vwho"><b>{e(name)}</b><span>{e(sub)}</span></div>'
                    f'<div class="strip" role="group" aria-label="{e(name)}: every referral">{cells}</div>'
                    f'<div class="vscore"><b>{passed}</b><span>of {n} on all 3 runs<br>{crit} critical</span></div>'
                    f'<span class="gate {"go" if go else "nogo"}">{"GO" if go else "NO-GO"}</span></div>')
    return ('<section class="verdict" aria-labelledby="verdict-h"><div class="vhead"><h2 id="verdict-h">Same 30 faxed referrals, same gate</h2>'
            '<p>Gate: <b>28 of 30 exactly right on every run, no packet marked ready while something is missing, no missed TB or hepatitis B screen</b></p></div>'
            + "".join(rows) +
            '<div class="legend"><span><i class="pass"></i>Right on all 3 runs</span><span><i class="fail"></i>Wrong or extra asks</span>'
            '<span><i class="crit"></i>Marked ready too early, or missed a screen</span><span>Each square is one referral. Select one to read it.</span></div></section>')


def week_section(ws):
    if not ws:
        return ""
    keys = [k for k, _, _ in SETUPS if k in ws]
    names = {k: nm for k, nm, _ in SETUPS}
    t = ws["truth"]
    rows = {k: ws[k] for k in keys}
    main = keys[0]
    m = rows[main]
    # signature visual: the week as a stacked bar per setup, drawn to scale (90 referrals = full width)
    W, H, gap = 900, 34, 18
    svg_rows = []
    for i, k in enumerate(keys):
        s = rows[k]
        parts = [("c-caught", s["caught"], "problem caught"), ("c-missed", s["missed"], "problem missed, marked ready"),
                 ("c-false", s["false_hold"], "held back with nothing wrong"),
                 ("c-ok", s["n"] - s["caught"] - s["missed"] - s["false_hold"], "ready, rightly")]
        x, rects = 0.0, []
        for cls, cnt, lab in parts:
            w = W * cnt / s["n"]
            if cnt:
                rects.append(f'<rect class="{cls}" x="{x:.1f}" y="{i * (H + gap) + 20}" width="{max(w - 2, 1):.1f}" height="{H}" rx="3"><title>{cnt} {lab}</title></rect>')
                if w > 34:
                    rects.append(f'<text class="{"lbl-d" if cls in ("c-caught", "c-missed") else "lbl"}" x="{x + 8:.1f}" y="{i * (H + gap) + 20 + H / 2 + 5}">{cnt}</text>')
            x += w
        rects.append(f'<text class="lbl" x="0" y="{i * (H + gap) + 14}">{e(names[k])}: {s["caught"]} of {s["truth_not_ready"]} problems caught, '
                     f'{s["missed"]} missed, {s["false_hold"]} held back for nothing</text>')
        svg_rows.append("".join(rects))
    svgH = len(keys) * (H + gap) + 10
    svg = f'<svg viewBox="0 0 {W} {svgH}" class="weekbar" role="img" aria-label="The intake week by setup">{"".join(svg_rows)}</svg>'
    legend = ('<div class="legend"><span><i class="lg caught"></i>Problem caught</span><span><i class="lg missed"></i>Problem missed, marked ready</span>'
              '<span><i class="lg false"></i>Held back with nothing wrong</span><span><i class="lg okc"></i>Ready, rightly</span></div>')
    rs = m["reasons"]
    mx = max(rs.values()) if rs else 1
    bars = "".join(f'<div class="bar"><span>{e(SHORT[f])}</span><i style="width:{100 * c / mx:.1f}%"></i><b>{c}</b></div>'
                   for f, c in sorted(rs.items(), key=lambda x: -x[1]))
    sites = "".join(
        f'<div class="tile"><b>Site {s}</b><span class="big">{v.get("ready", 0)}</span><span>ready of {sum(v.values())}</span>'
        f'<span class="sm">{v.get("request_info", 0)} requests, {v.get("pharmacist_review", 0)} pharmacist</span></div>'
        for s, v in sorted(m["by_site"].items()))
    drugs = "".join(
        f'<div class="tile"><b>{DRUG[d]}</b><span class="big">{v.get("ready", 0)}</span><span>ready of {sum(v.values())}</span>'
        f'<span class="sm">{v.get("request_info", 0)} requests, {v.get("pharmacist_review", 0)} pharmacist</span></div>'
        for d, v in sorted(m["by_drug"].items()))
    usage = ""
    if "cost_per_referral" in m:
        usage = (f' Claude cost about ${m["cost_per_referral"]:.3f} per referral (${m["cost_usd"]:.2f} for the week), '
                 f'{m["latency_median_s"]:.0f} s median to read a five-page fax ({m["latency_p90_s"]:.0f} s at the 90th percentile).')
        if m.get("false_hold") == 1 and (ROOT / "runs" / "claude" / "week.jsonl").exists():
            usage += (" The one referral held back for nothing is the evidence check working. On a smudged page Claude read"
                      " a member ID with one letter wrong, the quote did not match the page, and the packet went to the office"
                      " for the ID instead of going out with the wrong one.")
    return f'''<h2 id="week">An intake week: {t["n"]} referrals</h2>
<p class="note">A synthetic week of {t["n"]} faxed referrals across three sites, built from the same patterns as the eval, run once through each setup. {t["n"] - t["ready"]} of them have a real problem.{usage}</p>
<div class="chartcard">{svg}{legend}</div>
<h3 class="ct">What goes back to prescribers' offices ({e(names[main])})</h3>
<div class="bars">{bars}</div>
<h3 class="ct">By site and by drug</h3>
<div class="tiles">{sites}</div><div class="tiles">{drugs}</div>'''


def sample_section(samples):
    if not samples:
        return ""
    titles = {"R04": "Ready to submit", "R11": "TB test only ordered", "R22": "Retired MS code"}
    seg = ('<div class="seg" role="radiogroup" aria-label="Pick a sample packet">' + "".join(
        f'<button type="button" role="radio" aria-checked="{str(i == 0).lower()}" data-s="{cid}">{e(titles[cid])}</button>'
        for i, cid in enumerate(samples)) + '</div>')
    panes = []
    for cid, s in samples.items():
        f = s["form"]
        src = f["sources"]
        def row(label, val, key=None):
            q = src.get(key) if key else None
            cite = f'<span class="cite">p{q["page"]}: {e(q["quote"])}</span>' if q else ""
            return f'<tr><th>{e(label)}</th><td>{e(str(val)) if val else "<span class=miss>missing</span>"}{cite}</td></tr>'
        dx = "; ".join(f'{d["code"]} {d["description"]}'.strip() for d in f["diagnosis"])
        nppes = s["checks"].get("nppes", {})
        icd = s["checks"].get("icd10", {})
        api = (f'<p class="apis"><b>NPPES</b> {e(nppes.get("npi", ""))}: {"found, " + e(f["npi_registry"].rstrip(".")) if nppes.get("found") else "not found"}. '
               + " ".join(f'<b>ICD-10-CM</b> {e(c)}: {"valid, " + e(v["description"]) if v["exists"] else "not a billable code (category header)"}.' for c, v in icd.items())
               + '</p>')
        table = ('<table class="form">' + row("Patient", f["patient"], "patient_name") + row("Member ID", f["member_id"], "member_id")
                 + row("Prescriber NPI", f["npi"], "prescriber_npi") + row("Drug", f["drug"], "drug") + row("Dose", f["dose"], "dose")
                 + row("Diagnosis", dx) + row("Weight (kg)", f["weight_kg"], "weight_kg") + row("TB screen", f["tb_screen"], "tb_screen")
                 + row("Hepatitis B screen", f["hbv_screen"], "hbv_screen")
                 + row("Prior therapy", ", ".join(f["prior_therapies"]), None) + '</table>')
        out = (f'<div class="doc"><b>Letter of medical necessity (draft for the prescriber to sign)</b><pre>{e(s["letter"])}</pre></div>' if s["letter"]
               else f'<div class="doc"><b>Fax back to the prescriber\'s office</b><pre>{e(s["office_request"])}</pre></div>')
        fhir = json.dumps(s["fhir"]["entry"][0]["resource"], indent=1)
        img = f'<img class="faxpage" src="img/{cid}-p2.png" alt="Page 2 of the faxed referral {cid}, the order form" loading="lazy">'
        panes.append(f'<div class="pane" data-s="{cid}"><div class="two"><div>{img}</div><div>'
                     f'<p class="status"><span class="gate {"go" if s["status"] == "ready" else "nogo"}">{e(STATUS[s["status"]].upper())}</span> '
                     f'{e(issues_txt(s["issues"]))}</p>{table}{api}</div></div>{out}'
                     f'<details><summary>FHIR prior-auth request (Claim, use = preauthorization)</summary><pre>{e(fhir)}</pre></details></div>')
    return (f'<h2 id="packet">One packet, start to finish</h2><p class="note">What the intake specialist gets for three of the eval referrals ({e(next(iter(samples.values()))["source"])}). '
            'Every field cites the page and the words it came from.</p>' + seg + "".join(panes))


def case_rows(results):
    main = "claude" if results.get("claude") else "rules"
    by = {k: {c["id"]: c for c in r["cases"]} for k, r in results.items() if r}
    rows = []
    for c in CASES:
        cr = by[main][c["id"]]
        out = cr["runs"][0]["output"] or {}
        st = case_state(cr)
        others = " ".join(f'<span class="tag">keyword reader: {TAGS[case_state(by[k][c["id"]])]}</span>'
                          for k in ("rules",) if k in by and k != main)
        res_txt = {"pass": "Right on all 3 runs", "fail": "Wrong asks", "crit": "Critical miss"}[st]
        why = ""
        if st != "pass":
            bad = [r for r in cr["runs"] if not r["passed"]][0]
            bo = bad["output"] or {}
            exp, gotv = set(c["expected"]["issues"]), set(bo.get("issues", []))
            bits = [f'Said {STATUS[bo.get("status", "ready")].lower()}']
            if exp - gotv:
                bits.append("missed " + issues_txt(sorted(exp - gotv)))
            if gotv - exp:
                bits.append("also asked for " + issues_txt(sorted(gotv - exp)))
            why = "; ".join(bits)
        inp = c["input"]
        pages = "".join(f'<div class="doc"><b>Page {i}</b><pre>{e(p)}</pre></div>' for i, p in enumerate(inp["pages"], 1))
        got = f'{STATUS[out.get("status", "ready")]}: {issues_txt(out.get("issues", []))}'
        tier = "clean" if not c["expected"]["issues"] else "problem"
        rows.append(f'<tr id="{c["id"]}" data-tier="{tier}" data-miss="{st != "pass"}"><td class="n">{c["id"]}</td>'
                    f'<td class="tx"><b>{DRUG[inp["drug"]]}</b>, {e(inp["truth"]["payer"])}<details><summary>The five faxed pages (OCR text)</summary>{pages}</details></td>'
                    f'<td>{e(STATUS[c["expected"]["status"]])}<div class="ch">{e(issues_txt(c["expected"]["issues"]))}</div></td>'
                    f'<td class="v {"ok" if st == "pass" else "bad" + (" crit" if st == "crit" else "")}">{res_txt}'
                    + (f'<div class="why">{e(why)}</div>' if why else f'<div class="why">{e(got)}</div>') + f'<div class="ch">{others}</div></td></tr>')
    n_clean = sum(not c["expected"]["issues"] for c in CASES)
    seg = ('<div class="seg" role="radiogroup" aria-label="Filter referrals">'
           f'<button type="button" role="radio" aria-checked="true" data-t="all">All&nbsp; <span>{len(CASES)}</span></button>'
           f'<button type="button" role="radio" aria-checked="false" data-t="clean">Complete&nbsp; <span>{n_clean}</span></button>'
           f'<button type="button" role="radio" aria-checked="false" data-t="problem">Planted problem&nbsp; <span>{len(CASES) - n_clean}</span></button>'
           '<button type="button" role="radio" aria-checked="false" data-t="miss">Misses</button></div>')
    return (f'<h2 id="detail">Every referral</h2><p class="note">Results shown for {"Claude" if main == "claude" else "the keyword reader"}; the tag shows the other setup on the same referral.</p>'
            + seg + f'<div class="scroll"><table class="t" id="cases"><thead><tr><th>#</th><th>Referral</th><th>Right answer</th><th>Result</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div>')


PAGE_CSS = """
.strip{grid-template-columns:repeat(30,minmax(0,1fr));gap:3px}
.ct{margin:22px 0 8px;font:300 20px/1.2 var(--serif)}
.chartcard{border:1px solid var(--rule);border-radius:16px;background:#f7f7f5;padding:14px 16px;display:grid;gap:10px}
.weekbar{width:100%;height:auto;display:block}
.weekbar .lbl{font:400 15px var(--sans);fill:var(--ink)}.weekbar .lbl-d{font:500 15px var(--mono);fill:var(--paper)}
.c-caught{fill:var(--green)}.c-missed{fill:var(--ink)}.c-false{fill:var(--paper);stroke:var(--ink);stroke-width:1.5}.c-ok{fill:var(--rule-soft)}
.legend i.lg{display:inline-block;width:11px;height:11px;border-radius:2px;margin-right:6px;vertical-align:-1px}
.lg.caught{background:var(--green)}.lg.missed{background:var(--ink)}.lg.false{border:1.5px solid var(--ink);background:var(--paper)}.lg.okc{background:var(--rule-soft)}
.bars{display:grid;gap:8px;margin-top:10px}.bar{display:grid;grid-template-columns:13em 1fr 2.5em;align-items:center;gap:10px;font-size:14px}
.bar i{display:block;height:12px;border-radius:3px;background:var(--green)}.bar b{font:400 13px var(--mono);text-align:right}
.tiles{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:10px;margin-top:10px}
.tile{border:1px solid var(--rule);border-radius:16px;background:#f7f7f5;padding:12px 14px;display:grid;gap:2px;font-size:13px;color:var(--ink-2)}
.tile b{color:var(--ink);font-weight:500;font-size:14px}.tile .big{font:300 32px/1.1 var(--serif);color:var(--ink)}.tile .sm{font-size:12px}
.pane{margin-top:6px}.pane[hidden]{display:none}
.two{display:grid;grid-template-columns:minmax(0,5fr) minmax(0,7fr);gap:20px;align-items:start}
.faxpage{width:100%;height:auto;border:1px solid var(--rule);border-radius:10px;background:#fff}
.status{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin:0 0 10px;font-size:15px}
.status .gate{justify-self:auto}
table.form{width:100%;border-collapse:collapse;font-size:14px}
table.form th{text-align:left;font-weight:500;padding:6px 10px 6px 0;vertical-align:top;white-space:nowrap;width:9.5em}
table.form td{padding:6px 0;border-top:1px solid var(--rule-soft);overflow-wrap:anywhere}
.cite{display:block;font:400 12px/1.4 var(--mono);color:var(--ink-2);margin-top:2px}
.miss{font:500 12px var(--mono);border:1px solid var(--ink);border-radius:999px;padding:2px 8px}
.apis{font-size:13px;color:var(--ink-2);margin:10px 0 0}.apis b{color:var(--ink);font-weight:500}
q{display:block;margin-top:4px;color:var(--ink-2);font-style:italic}
.doc{border:1px solid var(--rule-soft);border-radius:10px;padding:10px 12px;margin-top:10px;background:#fff;font-size:14px}
.doc pre,.pane pre{white-space:pre-wrap;overflow-wrap:anywhere;font-size:12.5px;margin:6px 0 0}
details summary{cursor:pointer;color:var(--ink-2);font-size:13px;margin-top:8px}
.scroll{overflow-x:auto;max-width:100%}#cases td{vertical-align:top}
.steps{padding-left:20px}.steps li{margin-bottom:6px}
@media (max-width:760px){.two{grid-template-columns:1fr}.bar{grid-template-columns:9em 1fr 2em}}
"""

SCRIPT = """<script>
const seg=[...document.querySelectorAll('.seg button[data-t]')];
seg.forEach(b=>b.addEventListener('click',()=>{
 seg.forEach(x=>x.setAttribute('aria-checked',String(x===b)));
 const t=b.dataset.t;document.querySelectorAll('#cases tbody tr').forEach(r=>r.hidden=!(t==='all'||r.dataset.tier===t||(t==='miss'&&r.dataset.miss==='True')));
}));
const ss=[...document.querySelectorAll('.seg button[data-s]')];
function showS(s){ss.forEach(x=>x.setAttribute('aria-checked',String(x.dataset.s===s)));
 document.querySelectorAll('.pane').forEach(p=>p.hidden=p.dataset.s!==s);}
ss.forEach(b=>b.addEventListener('click',()=>showS(b.dataset.s)));
if(ss.length)showS(ss[0].dataset.s);
document.querySelectorAll('.cell').forEach(c=>c.addEventListener('click',()=>{
 document.querySelectorAll('#cases tr.lit').forEach(r=>r.classList.remove('lit'));
 const row=document.getElementById(c.dataset.case); if(row){row.hidden=false;row.classList.add('lit');}
}));
</script>"""


def _real_names():
    sys.path.insert(0, str(ROOT / "scripts"))
    from make_cases import PRESCRIBERS
    return [p["name"].split(",")[0].split() for ps in PRESCRIBERS.values() for p in ps]


def mask(text: str) -> str:
    """The prescriber NPIs are real NPPES records so the registry check is real. The page shows only their
    initials, so no real clinician's name appears on an invented referral or letter."""
    for parts in _real_names():
        first, last = parts[0], parts[-1]
        text = re.sub(rf"\b{re.escape(first)}\s+{re.escape(last)}\b", f"{first[0]}. {last[0]}.", text, flags=re.I)
        text = re.sub(rf"\b{re.escape(last)}\b", last[0] + ".", text, flags=re.I)
    return text


def masked_case(c: dict) -> dict:
    return json.loads(mask(json.dumps(c)))


def page_images(samples):
    """Small PNG of each sample's order page, from the same faxed PDF the agent read."""
    try:
        import pymupdf

        sys.path.insert(0, str(ROOT / "scripts"))
        from fax import render
    except ImportError:
        return
    (ROOT / "docs" / "img").mkdir(parents=True, exist_ok=True)
    by = {c["id"]: c["input"] for c in CASES}
    for cid in samples:
        pdf = ROOT / "data" / "pdf" / f"{cid}-masked.pdf"
        render(masked_case(by[cid]), pdf)
        doc = pymupdf.open(pdf)
        pix = doc[1].get_pixmap(dpi=60, clip=pymupdf.Rect(0, 0, doc[1].rect.width, doc[1].rect.height * 0.45))
        pix.save(ROOT / "docs" / "img" / f"{cid}-p2.png")


def main():
    results = {k: load(k) for k, _, _ in SETUPS}
    wsp, smp = ROOT / "runs" / "week_summary.json", ROOT / "runs" / "samples.json"
    ws = json.loads(wsp.read_text()) if wsp.exists() else None
    samples = json.loads(smp.read_text()) if smp.exists() else None
    if samples:
        page_images(samples)
    claude = results.get("claude")
    desc = "An agent that turns a faxed infusion referral into a prior-auth-ready packet, with every field cited and checked against public registries."
    if claude:
        st = [case_state(c) for c in claude["cases"]]
        desc = (f"Reading faxed infusion referrals, Claude gets {st.count('pass')} of 30 packets exactly right on every run "
                f"with {st.count('crit')} critical misses; a template and keyword reader fails the gate.")
    page = f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Referral to prior-auth packet</title><meta name="description" content="{e(desc)}">
<style>{CSS}{PAGE_CSS}</style></head><body><main>
<div class="head"><h1>Referral to prior-auth packet</h1>
<p class="lead">An intake agent for infusion centers. It reads a faxed referral, checks the prescriber, the diagnosis code and the drug against public registries, and returns either a prior-auth packet ready to submit or a short request to the prescriber's office for exactly what is missing.</p></div>
{verdict_card(results)}
<div class="layout"><div class="content">
<h2 id="why">Why it matters</h2>
<p class="point">Every day a referral sits in intake is a day the patient waits for treatment. Most delays are not denials; they are packets that go out missing a TB result, a weight, or the therapies already tried, or that carry an ICD-10 code that stopped being billable. <b>Submitting a packet that is not ready is the expensive mistake</b>, and so is missing a required safety screen, so the gate blocks go-live on a single one.</p>
<h2 id="how">How it works</h2>
<ol class="steps note"><li><b>Read.</b> Claude reads the fax page images (no text layer) and fills every packet field with the page number and the exact words it read. A planned or pending test does not count as a result.</li>
<li><b>Guard.</b> A field survives only if its quote is really on the page it cites. IDs, the NPI, dates of birth and codes must match the page exactly, and a test result whose quote says pending or ordered does not count.</li>
<li><b>Check.</b> The NPI goes to the NPPES registry (does it exist, is it this clinician), each ICD-10 code to NLM's ICD-10-CM table (complete and current), and the drug to RxNorm. Each drug's checklist and labeled uses are written as rules from its FDA label, and a weekly job re-reads the labels on openFDA to confirm those sentences are still there.</li>
<li><b>Decide.</b> Rules, not the model, set the status: ready to submit, a request to the office listing what is missing, or pharmacist review when the diagnosis is not a labeled use. Ready packets get the PA form, a draft letter of medical necessity, and a FHIR prior-auth request.</li></ol>
{sample_section(samples)}
{week_section(ws)}
{case_rows(results)}
</div>
<aside class="side" aria-label="About this build">
<nav aria-label="On this page"><a href="#why">Why it matters</a><a href="#how">How it works</a>{'<a href="#packet">One packet</a>' if samples else ""}{'<a href="#week">An intake week</a>' if ws else ""}<a href="#detail">Every referral</a></nav>
<div><h3>Data</h3><p>Referrals are synthetic: patients, clinics, member IDs and clinical details are invented, and the faxes are rendered and degraded by the build. Prescriber NPIs are real public NPPES records, used so the registry check runs live; this page shows those prescribers by initials only, and they have nothing to do with these referrals. Registry, code and label answers come live from NPPES, NLM ICD-10-CM, RxNorm and openFDA. Problem rates in the week are illustrative, not measured. Scoring uses golive-gate.</p></div>
<div><h3>Run it yourself</h3><p>Python 3.12. The baseline and the recorded runs need no key; live reads need ANTHROPIC_API_KEY.</p><pre>pip install -r requirements.txt
python -m pytest -q tests
golive run golive.yml --agent agent:rules
python scripts/record_claude.py</pre></div>
<div><a class="pill" href="https://github.com/pg2342-hub/{REPO}">Code on GitHub</a></div>
</aside></div></main>{SCRIPT}</body></html>'''
    (ROOT / "docs").mkdir(exist_ok=True)
    out = ROOT / "docs" / "index.html"
    out.write_text(mask(page), encoding="utf-8")
    (ROOT / "docs" / ".nojekyll").write_text("")
    subprocess.run([sys.executable, str(ROOT / "scripts" / "demo_chrome.py"), str(out), "--repo", REPO], check=True)
    print("wrote", out)


if __name__ == "__main__":
    main()
