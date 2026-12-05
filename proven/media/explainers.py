"""Animated, voiced explainers for a client who asks "what happened to my money?".

    build(kind, user=None, org_id="org_keane_keith") -> dict
    available() -> [{kind, title, one_line}]

Every figure comes from the engine, is proved by Lean (proven.engine.proofs), and
the narration passes the figure gate (proven.engine.gate) before anything is
rendered. The narration is voiced by ElevenLabs; without a key the video still
renders, silent, with burned-in captions. Results are cached by a hash of
(kind, script, scenes), so a rebuild costs no TTS credits.
"""
from __future__ import annotations

import hashlib
import os
import json
import re
import time
from pathlib import Path
from typing import Any

from proven import config
from proven.engine.pdftext import fmt_p

KINDS: dict[str, dict[str, str]] = {
    "october_payout": {
        "title": "Where your October money went",
        "one_line": "Hollybush's October statement step by step: rent in, fees and repairs out, and a deposit that isn't yours.",
    },
    "chancellor_2027": {
        "title": "The Budget change from April 2027",
        "one_line": "Property income tax rates rise by 2 points from 6 April 2027: what it costs you and what to set aside.",
    },
}


def available() -> list[dict[str, str]]:
    return [{"kind": k, **v} for k, v in KINDS.items()]


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s.strip()]


# ----------------------------------------------------------------------------- October payout


def _october(proofs) -> dict[str, Any]:
    from proven.engine import carter_engine as ce

    led = ce.build_ledger()
    st = next((s for s in led.books.statements if s.period_end.month == 10 and s.period_end.year == 2026), None)
    if st is None:
        raise LookupError("October Hollybush statement not found in the pack")
    by: dict[str, list] = {}
    for l in st.lines:
        by.setdefault(l.kind, []).append(l)
    tot = lambda k: sum(l.amount_p for l in by.get(k, []))  # noqa: E731
    rent, mgmt, setup, repairs, deposit = tot("rent"), tot("mgmt_fee"), tot("setup_fee"), tot("repair"), tot("tenant_funds")
    payout = st.remitted_p
    boiler = min(by.get("repair", []), key=lambda l: l.amount_p)  # the biggest cost
    rec = next((r for r in led.reconciliations if r["statement"].number == st.number), None)
    bank = rec["bank"] if rec else None
    rent_only = payout - deposit

    proofs.add("Rent collected", "sum", {"label": "rent", "items_p": [l.amount_p for l in by.get("rent", [])]}, {"total_p": rent})
    proofs.add("Management fees", "sum", {"label": "fees", "items_p": [l.amount_p for l in by.get("mgmt_fee", [])]}, {"total_p": mgmt})
    proofs.add("Tenancy set-up", "sum", {"label": "setup", "items_p": [l.amount_p for l in by.get("setup_fee", [])]}, {"total_p": setup})
    proofs.add("Repairs", "sum", {"label": "repairs", "items_p": [l.amount_p for l in by.get("repair", [])]}, {"total_p": repairs})
    proofs.add("Tenant funds", "sum", {"label": "tenant funds", "items_p": [l.amount_p for l in by.get("tenant_funds", [])]}, {"total_p": deposit})
    proofs.add("Statement adds up to the payout", "sum", {"label": st.number, "items_p": [rent, mgmt, setup, repairs, deposit]}, {"total_p": payout})
    if bank is not None:
        proofs.add("Payout = bank credit", "sum", {"label": "bank", "items_p": [l.amount_p for l in st.lines]}, {"total_p": bank.amount_p})
    proofs.add("Payout without the deposit", "difference", {"a_p": payout, "b_p": deposit}, {"diff_p": rent_only})

    bank_date = f"{bank.date:%-d %B}" if bank is not None else f"{st.payout_date:%-d %B}"
    script = (
        f"Hi Helen. Here's where your October money went. "
        f"Hollybush collected {fmt_p(rent)} in rent across your three flats. "
        f"They took {fmt_p(-mgmt)} in management fees and {fmt_p(-setup)} to set up Marcus's tenancy. "
        f"Repairs came to {fmt_p(-repairs)}, and the new boiler for Flat 1 was {fmt_p(-boiler.amount_p)} of that. "
        f"Then they added {fmt_p(deposit)} of tenant funds. That's Marcus's deposit, so it isn't yours to keep, "
        f"and it must be protected in a government scheme. "
        f"That's how {fmt_p(payout)} reached your bank on {bank_date}. Without the deposit, October paid you {fmt_p(rent_only)}."
    )
    caps = _sentences(script)
    scenes = [
        {"type": "title", "title": KINDS["october_payout"]["title"],
         "subtitle": f"Hollybush statement {st.number} · {st.period_start:%-d %b} – {st.period_end:%-d %b %Y}", "weight": 0.9},
        {"type": "waterfall", "title": "October, step by step", "weight": 3.2, "steps": [
            {"label": "Rent collected (3 flats)", "amount_p": rent, "kind": "start"},
            {"label": "Management fees (12% + VAT)", "amount_p": mgmt, "kind": "minus"},
            {"label": "New tenancy set-up", "amount_p": setup, "kind": "minus"},
            {"label": "Repairs", "amount_p": repairs, "kind": "minus", "note": f"Flat 1 boiler {fmt_p(-boiler.amount_p)}"},
            {"label": "Tenant funds", "amount_p": deposit, "kind": "flag", "note": "Marcus's deposit - not yours, protect it"},
            {"label": f"Paid to you, {bank_date}", "amount_p": payout, "kind": "end", "note": "matches your bank statement"},
        ]},
        {"type": "bullets", "title": "What this means", "weight": 1.6, "items": [
            f"Protect Marcus's deposit ({fmt_p(deposit)}) in a government scheme today",
            f"Without the deposit, October paid you {fmt_p(rent_only)}",
            "The boiler was a repair, so it reduces your tax",
        ]},
        {"type": "end", "title": "Every figure checked", "weight": 0.9, "lines": [
            "Each amount traces to the October statement and your bank.",
            "Proved by the Lean kernel. Fiona reviews before you act.",
        ]},
    ]
    excel = {
        "title": "Helen Carter - October 2026 payout explained",
        "subtitle": f"Hollybush statement {st.number}",
        "sections": [
            {"heading": "From rent to payout", "table": {"columns": ["Step", "Amount", "Source"], "money_cols": [1], "rows": [
                ["Rent collected", rent, st.source], ["Management fees", mgmt, st.source], ["Tenancy set-up", setup, st.source],
                ["Repairs", repairs, st.source], ["Tenant funds (deposit - not income)", deposit, st.source],
                ["Total paid to you", payout, bank.source if bank is not None else st.source]]}},
            {"heading": "Every line", "table": {"columns": ["Flat", "Line", "Amount", "Where"], "money_cols": [2], "rows": [
                [l.flat, l.text, l.amount_p, f"page {l.page}, line {l.line}"] for l in st.lines]}},
        ],
        "footer": "Keane & Keith synthetic data, Alfrd (CC BY 4.0). Figures proved by the Lean 4 kernel.",
    }
    return {"script": script, "captions": caps, "scenes": scenes, "excel": excel}


# ----------------------------------------------------------------------------- Budget change 2027


def _chancellor(proofs) -> dict[str, Any]:
    from proven.engine import carter_engine as ce
    from proven.rules import uk_tax

    proj = ce.advise_set_aside(certify=False)["projection"]
    salary, profit, finance = proj["salary_p"], proj["profit_p"], proj["finance_costs_p"]
    y1, y2 = uk_tax.TAX_YEARS["2026-27"], uk_tax.TAX_YEARS["2027-28"]
    before = uk_tax.property_tax("2026-27", salary, profit, finance)
    after = uk_tax.property_tax("2027-28", salary, profit, finance)
    extra = after.extra_tax_p - before.extra_tax_p
    monthly = uk_tax.split_each(extra, 12)
    for yr, r in (("2026-27", before), ("2027-28", after)):
        proofs.add(f"Tax on the flats under {yr} rules", "property_tax",
                   {"year": yr, "employment_income_p": salary, "property_profit_p": profit, "finance_costs_p": finance},
                   {"extra_tax_p": r.extra_tax_p, "finance_credit_p": r.finance_credit_p, "tax_employment_only_p": r.tax_employment_only_p,
                    "tax_total_before_credit_p": r.tax_total_before_credit_p, "personal_allowance_p": r.personal_allowance_p})
        proofs.add(f"Property slice before credit ({yr})", "difference",
                   {"a_p": r.tax_total_before_credit_p, "b_p": r.tax_employment_only_p}, {"diff_p": r.tax_total_before_credit_p - r.tax_employment_only_p})
    proofs.add("Extra tax a year from the change", "difference", {"a_p": after.extra_tax_p, "b_p": before.extra_tax_p}, {"diff_p": extra})
    proofs.add("Extra to set aside each month", "split", {"total_p": extra, "parts": 12}, {"each_p": monthly})

    pct = lambda bp: bp / 100  # noqa: E731
    script = (
        f"Hi Helen. In the November 2025 Budget, the Chancellor raised the tax on property income from April 2027. "
        f"The basic rate goes from {pct(y1.property_basic_bp):g} to {pct(y2.property_basic_bp):g} percent, the higher rate from "
        f"{pct(y1.property_higher_bp):g} to {pct(y2.property_higher_bp):g}, and the top rate from {pct(y1.property_additional_bp):g} to "
        f"{pct(y2.property_additional_bp):g}. Your mortgage interest credit rises from {pct(y1.finance_credit_bp):g} to "
        f"{pct(y2.finance_credit_bp):g} percent, which helps a little. "
        f"On this year's figures, tax on your flats would go from {fmt_p(before.extra_tax_p)} to {fmt_p(after.extra_tax_p)}, "
        f"an extra {fmt_p(extra)} a year. So from April 2027, put aside about {fmt_p(monthly)} more each month. "
        f"Nothing changes before then."
    )
    caps = _sentences(script)
    scenes = [
        {"type": "title", "title": KINDS["chancellor_2027"]["title"], "subtitle": "Budget, 26 November 2025 · applies from 6 April 2027", "weight": 0.9},
        {"type": "compare", "title": "What the Chancellor changed", "unit": "%", "weight": 2.4, "rows": [
            {"label": "Basic rate on property income", "before": pct(y1.property_basic_bp), "after": pct(y2.property_basic_bp)},
            {"label": "Higher rate", "before": pct(y1.property_higher_bp), "after": pct(y2.property_higher_bp)},
            {"label": "Top rate", "before": pct(y1.property_additional_bp), "after": pct(y2.property_additional_bp)},
            {"label": "Mortgage interest credit", "before": pct(y1.finance_credit_bp), "after": pct(y2.finance_credit_bp), "good": "up"},
        ]},
        {"type": "compare", "title": "What it means for your flats", "unit": "£", "weight": 1.8, "rows": [
            {"label": "Tax on your flats a year", "before": before.extra_tax_p, "after": after.extra_tax_p},
            {"label": "Mortgage interest credit", "before": before.finance_credit_p, "after": after.finance_credit_p, "good": "up"},
        ]},
        {"type": "bullets", "title": "What to do", "weight": 1.4, "items": [
            f"From April 2027, set aside about {fmt_p(monthly)} more a month",
            f"That covers the extra {fmt_p(extra)} a year",
            "Nothing changes for this tax year",
        ]},
        {"type": "end", "title": "Every figure checked", "weight": 0.8, "lines": [
            "Rates from the GOV.UK technical note (26 Nov 2025).",
            "Proved by the Lean kernel. Fiona reviews before you act.",
        ]},
    ]
    excel = {
        "title": "Helen Carter - Budget change from April 2027, before and after",
        "subtitle": "Same profit, mortgage interest and salary; 2026-27 rules vs 2027-28 rules",
        "sections": [
            {"heading": "Rates", "table": {"columns": ["Rate", "2026-27", "2027-28"], "rows": [
                ["Property income basic rate", f"{pct(y1.property_basic_bp):g}%", f"{pct(y2.property_basic_bp):g}%"],
                ["Property income higher rate", f"{pct(y1.property_higher_bp):g}%", f"{pct(y2.property_higher_bp):g}%"],
                ["Property income top rate", f"{pct(y1.property_additional_bp):g}%", f"{pct(y2.property_additional_bp):g}%"],
                ["Mortgage interest credit", f"{pct(y1.finance_credit_bp):g}%", f"{pct(y2.finance_credit_bp):g}%"]]}},
            {"heading": "Your figures", "table": {"columns": ["Line", "Before (2026-27 rules)", "After (2027-28 rules)"], "money_cols": [1, 2], "rows": [
                ["Salary (PAYE covers it)", salary, salary],
                ["Property profit", profit, profit],
                ["Mortgage interest (finance costs)", finance, finance],
                ["Tax on the property slice, before credit", before.tax_total_before_credit_p - before.tax_employment_only_p,
                 after.tax_total_before_credit_p - after.tax_employment_only_p],
                ["Mortgage interest credit", before.finance_credit_p, after.finance_credit_p],
                ["Tax on your flats", before.extra_tax_p, after.extra_tax_p]]}},
            {"heading": "The difference", "table": {"columns": ["Line", "Amount"], "money_cols": [1], "rows": [
                ["Extra tax a year", extra], ["Extra to set aside each month (12 months)", monthly]]}},
            {"heading": "Source", "paragraphs": [uk_tax.URL_PROPERTY_RATES_NOTE]},
        ],
        "footer": "Keane & Keith synthetic data, Alfrd (CC BY 4.0). Figures proved by the Lean 4 kernel.",
    }
    return {"script": script, "captions": caps, "scenes": scenes, "excel": excel}


BUILDERS = {"october_payout": _october, "chancellor_2027": _chancellor}
RENDER_VERSION = 3  # bump when the look changes; TTS audio stays cached by text


# ----------------------------------------------------------------------------- build


def _cache_dir() -> Path:
    d = config.settings.data_dir / "media" / "explainers"
    d.mkdir(parents=True, exist_ok=True)
    return d


def build(kind: str, user: dict | None = None, org_id: str = "org_keane_keith") -> dict[str, Any]:
    from proven.docs import generate
    from proven.engine import gate
    from proven.engine.proofs import Proofs
    from proven.media import tts, video
    from proven.storage import files

    if kind not in BUILDERS:
        raise LookupError(f"unknown explainer {kind!r}; available: {', '.join(BUILDERS)}")
    started = time.time() - 1
    proofs = Proofs()
    spec = BUILDERS[kind](proofs)
    script, scenes = spec["script"], spec["scenes"]
    key = hashlib.sha256(json.dumps([RENDER_VERSION, kind, script, scenes, org_id, tts.MODEL, os.environ.get("ELEVENLABS_VOICE_ID", "")], sort_keys=True, default=str).encode()).hexdigest()[:24]
    cached = _cache_dir() / f"{key}.json"
    if cached.exists():
        res = json.loads(cached.read_text())
        if Path(res.get("video_path", "")).exists():
            res["cached"] = True
            return _rebase(res)

    proofs.run()
    verdict = gate.check(script, started)
    if not proofs.all_verified() or not verdict.ok:
        raise ValueError(f"explainer {kind} refused: proofs {proofs.summary()['verified']}/{proofs.summary()['total']}, "
                         f"unproven figures in narration: {verdict.unproven}")
    if len(script) > 650:
        raise ValueError(f"narration too long ({len(script)} chars)")

    audio, voice = None, True
    try:
        audio = tts.synthesize(script)
    except tts.TTSUnavailable:
        voice = False
    # spread the narration over the scenes for burned-in captions (by sentence, weighted by scene length)
    caps = spec["captions"]
    weights = [float(s.get("weight", 1.0)) for s in scenes]
    bounds, acc = [], 0.0
    for w in weights:
        acc += w
        bounds.append(acc / sum(weights))
    total_chars = sum(len(c) for c in caps) or 1
    seen, per_scene = 0, [[] for _ in scenes]
    for c in caps:
        mid = (seen + len(c) / 2) / total_chars
        idx = next(i for i, b in enumerate(bounds) if mid <= b + 1e-9)
        per_scene[idx].append(c)
        seen += len(c)
    for sc, cs in zip(scenes, per_scene):
        sc["caption"] = " ".join(cs)
    out = _cache_dir() / f"{key}.mp4"
    t0 = time.time()
    video.render(scenes, audio, out)
    render_s = round(time.time() - t0, 1)

    row = files.save_file(org_id, f"{kind}.mp4", out.read_bytes(), created_by="agent", client="carter", folder="explainers",
                          meta={"kind": kind, "voice": voice})
    video_url = files.share_url(row["id"], hours=24 * 14)
    xl = generate.create_and_store(org_id, "xlsx", generate.spec_from_dict(spec["excel"]), client="carter", folder="explainers")
    res = {
        "kind": kind, "title": KINDS[kind]["title"], "script": script, "scenes": scenes,
        "video_path": row.get("path") or str(out), "video_file_id": row["id"], "video_url": video_url,
        "audio_path": str(audio) if audio else "", "excel_url": xl.get("share_url", ""), "excel_file_id": xl.get("id", ""),
        "gate": verdict.to_dict(), "certificate_ids": proofs.ids(), "proofs": proofs.summary(),
        "voice": voice, "render_seconds": render_s, "size_bytes": out.stat().st_size, "cached": False,
    }
    cached.write_text(json.dumps(res, default=str))
    return res


def _rebase(res: dict[str, Any]) -> dict[str, Any]:
    """Share links are stored with the base URL of the day; serve them on the current one (tunnels change)."""
    base = config.settings.public_base_url
    for k in ("video_url", "excel_url"):
        u = res.get(k) or ""
        if "/s/" in u:
            res[k] = base + u[u.index("/s/"):]
    return res
