"""Turn computed figures into Lean certificates checked by the Lean kernel.

For every claimed figure we generate a Lean theorem such as

    theorem cert_ab12 : (propertyTax y2026_27 3600000 2000000 1500000).extraTax = 214600 := by decide

and run it against the `Alfie` library in `lean/`. A certificate is marked
verified only if

  * Lean exits cleanly for that theorem (no error attributed to its lines),
  * `#print axioms` shows nothing beyond propext / Classical.choice / Quot.sound
    (so no `sorryAx` and no `Lean.ofReduceBool`, i.e. no native_decide),
  * the generated source contains no `sorry`, `admit` or `native_decide`,
  * the Lean rule tables used equal the Python rule tables (a `table_*`
    theorem in the same file proves it).

The generated source is built only from validated integers, dates and known
tax-year names, never from free text, so a document cannot inject Lean code.
"""
from __future__ import annotations

import json
import re
import subprocess
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from alfie import config
from alfie.core import store
from alfie.rules import uk_tax

ALLOWED_AXIOMS = {"propext", "Classical.choice", "Quot.sound"}
FORBIDDEN = re.compile(r"\b(sorry|admit|native_decide)\b")
LEAN_TIMEOUT_S = 180

store.register_schema(
    """
CREATE TABLE IF NOT EXISTS certificates (
  id TEXT PRIMARY KEY, kind TEXT NOT NULL, label TEXT DEFAULT '', claim TEXT NOT NULL,
  inputs TEXT NOT NULL, outputs TEXT NOT NULL, checked_keys TEXT, verified INTEGER NOT NULL,
  lean_file TEXT, axioms TEXT, checked_at REAL, duration_ms INTEGER, log TEXT,
  rules_version TEXT, reverified_at REAL, reverify_ok INTEGER
);
"""
)

_build_lock = threading.Lock()
_avail_cache: dict[str, bool] = {}


class ClaimError(ValueError):
    """The claim could not be turned into Lean (bad kind, input or output)."""


@dataclass
class Certificate:
    id: str
    kind: str
    claim: str
    inputs: dict
    outputs: dict
    verified: bool
    lean_file: str
    axioms: list[str]
    checked_at: float
    duration_ms: int
    log: str
    rules_version: str
    checked_keys: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


# ----------------------------------------------------------------------------- Lean toolchain


def _lake() -> Path:
    return Path(config.settings.lean_bin).expanduser().parent / "lake"


def lean_available() -> bool:
    key = config.settings.lean_bin
    if key in _avail_cache:
        return _avail_cache[key]
    ok = False
    try:
        lean = Path(config.settings.lean_bin).expanduser()
        if lean.exists() and _lake().exists():
            r = subprocess.run([str(lean), "--version"], capture_output=True, text=True, timeout=30)
            ok = r.returncode == 0
    except Exception:
        ok = False
    _avail_cache[key] = ok
    return ok


def lean_version() -> str:
    try:
        r = subprocess.run([str(Path(config.settings.lean_bin).expanduser()), "--version"],
                           capture_output=True, text=True, timeout=30)
        return r.stdout.strip()
    except Exception:
        return "unknown"


def _sources(project: Path) -> list[Path]:
    return [project / "Alfie.lean", *sorted((project / "Alfie").glob("*.lean"))]


def ensure_built() -> tuple[bool, str]:
    """Build the Alfie library if its .olean files are missing or stale."""
    project = config.settings.lean_project
    olean = project / ".lake" / "build" / "lib" / "lean" / "Alfie.olean"
    with _build_lock:
        newest = max((p.stat().st_mtime for p in _sources(project) if p.exists()), default=0)
        if olean.exists() and olean.stat().st_mtime >= newest:
            return True, ""
        try:
            r = subprocess.run([str(_lake()), "build"], cwd=project, capture_output=True, text=True,
                               timeout=600)
        except Exception as e:  # pragma: no cover
            return False, f"lake build failed: {e}"
        return r.returncode == 0, (r.stdout + r.stderr)[-4000:]


# ----------------------------------------------------------------------------- claim building


def _nat(v: Any, name: str) -> int:
    if isinstance(v, bool) or not isinstance(v, int):
        if isinstance(v, str) and re.fullmatch(r"\d+", v.strip()):
            v = int(v.strip())
        else:
            raise ClaimError(f"{name} must be a non-negative integer, got {v!r}")
    if v < 0:
        raise ClaimError(f"{name} must be non-negative, got {v}")
    return v


def _int(v: Any, name: str) -> int:
    if isinstance(v, bool) or not isinstance(v, int):
        if isinstance(v, str) and re.fullmatch(r"-?\d+", v.strip()):
            return int(v.strip())
        raise ClaimError(f"{name} must be an integer, got {v!r}")
    return v


def _bool(v: Any, name: str) -> bool:
    if isinstance(v, bool):
        return v
    raise ClaimError(f"{name} must be true or false, got {v!r}")


def _date(v: Any, name: str) -> date:
    try:
        d = v if isinstance(v, date) else date.fromisoformat(str(v))
    except Exception:
        raise ClaimError(f"{name} must be an ISO date YYYY-MM-DD, got {v!r}") from None
    if d.year < 1:
        raise ClaimError(f"{name} year must be at least 1")
    return d


def _year(v: Any) -> uk_tax.TaxYear:
    if v not in uk_tax.TAX_YEARS:
        raise ClaimError(f"unknown tax year {v!r}; known: {sorted(uk_tax.TAX_YEARS)}")
    return uk_tax.TAX_YEARS[v]


def _ilit(n: int) -> str:
    return f"({n} : Int)"


def _blit(b: bool) -> str:
    return "true" if b else "false"


def _dlit(d: date) -> str:
    return f"({d.year}, {d.month}, {d.day})"


PROPERTY_KEYS = {
    "extra_tax_p": "extraTax",
    "finance_credit_p": "financeCredit",
    "tax_employment_only_p": "taxEmploymentOnly",
    "tax_total_before_credit_p": "taxTotalBeforeCredit",
    "personal_allowance_p": "personalAllowance",
}
BAND_FIELDS = {"basic": ("basicSlice", "basicTax"), "higher": ("higherSlice", "higherTax"),
               "additional": ("additionalSlice", "additionalTax")}

KINDS = ("property_tax", "income_tax", "payments_on_account", "letting_fee", "sum", "difference",
         "deadline", "penalty_range", "split", "weeks_rent",
         "class4_nic", "corporation_tax", "vat_from_gross", "vat_due", "cis_deduction", "vat_threshold", "annualise")


def build_claim(kind: str, inputs: dict, outputs: dict) -> tuple[str, set[str], list[str]]:
    """Return (Lean proposition, tax years whose tables it uses, output keys checked)."""
    if not isinstance(inputs, dict) or not isinstance(outputs, dict):
        raise ClaimError("inputs and outputs must be objects")
    conj: list[str] = []
    checked: list[str] = []
    years: set[str] = set()

    def eq(lhs: str, rhs: str, key: str) -> None:
        conj.append(f"{lhs} = {rhs}")
        checked.append(key)

    if kind == "property_tax":
        ty = _year(inputs.get("year"))
        years.add(ty.name)
        e = _nat(inputs.get("employment_income_p"), "employment_income_p")
        p = _nat(inputs.get("property_profit_p"), "property_profit_p")
        f = _nat(inputs.get("finance_costs_p"), "finance_costs_p")
        expr = f"(propertyTax {ty.lean_name} {e} {p} {f})"
        for key, fld in PROPERTY_KEYS.items():
            if key in outputs:
                eq(f"{expr}.{fld}", str(_nat(outputs[key], key)), key)
        if "bands" in outputs:
            for band in outputs["bands"]:
                name, slice_p, tax_p = band
                if name not in BAND_FIELDS:
                    raise ClaimError(f"unknown band {name!r}")
                sf, tf = BAND_FIELDS[name]
                conj.append(f"{expr}.{sf} = {_nat(slice_p, 'band slice')}")
                conj.append(f"{expr}.{tf} = {_nat(tax_p, 'band tax')}")
            checked.append("bands")
    elif kind == "income_tax":
        ty = _year(inputs.get("year"))
        years.add(ty.name)
        x = _nat(inputs.get("total_income_p"), "total_income_p")
        if "tax_p" in outputs:
            eq(f"incomeTax {ty.lean_name} {x}", str(_nat(outputs["tax_p"], "tax_p")), "tax_p")
    elif kind == "payments_on_account":
        l_ = _nat(inputs.get("prev_liability_p"), "prev_liability_p")
        s = _nat(inputs.get("prev_at_source_p"), "prev_at_source_p")
        expr = f"(paymentsOnAccount {l_} {s})"
        if "required" in outputs:
            eq(f"{expr}.1", _blit(_bool(outputs["required"], "required")), "required")
        if "each_p" in outputs:
            eq(f"{expr}.2", str(_nat(outputs["each_p"], "each_p")), "each_p")
    elif kind == "letting_fee":
        r = _nat(inputs.get("rent_p"), "rent_p")
        rate = _nat(inputs.get("rate_bp", 1200), "rate_bp")
        vat = _nat(inputs.get("vat_bp", 2000), "vat_bp")
        expr = f"(lettingFee {r} {rate} {vat})"
        for key, sel in (("fee_p", ".1"), ("vat_p", ".2.1"), ("total_p", ".2.2")):
            if key in outputs:
                eq(f"{expr}{sel}", str(_nat(outputs[key], key)), key)
    elif kind == "sum":
        items = inputs.get("items_p")
        if not isinstance(items, list):
            raise ClaimError("items_p must be a list of integers")
        lits = ", ".join(_ilit(_int(x, "items_p[]")) for x in items)
        if "total_p" in outputs:
            eq(f"sumInt [{lits}]", _ilit(_int(outputs["total_p"], "total_p")), "total_p")
    elif kind == "difference":
        a = _int(inputs.get("a_p"), "a_p")
        b = _int(inputs.get("b_p"), "b_p")
        if "diff_p" in outputs:
            eq(f"difference {_ilit(a)} {_ilit(b)}", _ilit(_int(outputs["diff_p"], "diff_p")), "diff_p")
    elif kind == "deadline":
        d = _date(inputs.get("received"), "received")
        n = _nat(inputs.get("days", uk_tax.DEPOSIT_PROTECTION_DAYS), "days")
        if "deadline" in outputs:
            eq(f"addDays {_dlit(d)} {n}", _dlit(_date(outputs["deadline"], "deadline")), "deadline")
    elif kind == "penalty_range":
        d = _nat(inputs.get("deposit_p"), "deposit_p")
        if "min_p" in outputs:
            eq(f"(depositPenalty {d}).1", str(_nat(outputs["min_p"], "min_p")), "min_p")
        if "max_p" in outputs:
            eq(f"(depositPenalty {d}).2", str(_nat(outputs["max_p"], "max_p")), "max_p")
    elif kind == "split":
        t = _nat(inputs.get("total_p"), "total_p")
        parts = _nat(inputs.get("parts"), "parts")
        if parts == 0:
            raise ClaimError("parts must be positive")
        if "each_p" in outputs:
            eq(f"splitEach {t} {parts}", str(_nat(outputs["each_p"], "each_p")), "each_p")
    elif kind == "weeks_rent":
        m = _nat(inputs.get("monthly_rent_p"), "monthly_rent_p")
        w = _nat(inputs.get("weeks"), "weeks")
        if "amount_p" in outputs:
            eq(f"weeksRent {m} {w}", str(_nat(outputs["amount_p"], "amount_p")), "amount_p")
    elif kind == "class4_nic":
        year = inputs.get("year")
        if year not in uk_tax.CLASS4:
            raise ClaimError(f"no Class 4 table for {year!r}")
        if uk_tax.CLASS4[year] != (1257000, 5027000, 600, 200):
            raise ClaimError("the Class 4 table changed: update lean/Alfie/Basic.lean class4Nic first")
        x = _nat(inputs.get("profit_p"), "profit_p")
        if "nic_p" in outputs:
            eq(f"class4Nic {x}", str(_nat(outputs["nic_p"], "nic_p")), "nic_p")
    elif kind == "corporation_tax":
        x = _nat(inputs.get("profit_p"), "profit_p")
        if "tax_p" in outputs:
            eq(f"corporationTax {x}", str(_nat(outputs["tax_p"], "tax_p")), "tax_p")
    elif kind == "vat_from_gross":
        g = _nat(inputs.get("gross_p"), "gross_p")
        r = _nat(inputs.get("rate_bp", 2000), "rate_bp")
        if "vat_p" in outputs:
            eq(f"vatFromGross {g} {r}", str(_nat(outputs["vat_p"], "vat_p")), "vat_p")
    elif kind == "vat_due":
        o = _nat(inputs.get("output_vat_p"), "output_vat_p")
        i_ = _nat(inputs.get("input_vat_p"), "input_vat_p")
        if "due_p" in outputs:
            eq(f"vatDue {o} {i_}", _ilit(_int(outputs["due_p"], "due_p")), "due_p")
    elif kind == "cis_deduction":
        l_ = _nat(inputs.get("labour_p"), "labour_p")
        r = _nat(inputs.get("rate_bp", 2000), "rate_bp")
        if "deduction_p" in outputs:
            eq(f"cisDeduction {l_} {r}", str(_nat(outputs["deduction_p"], "deduction_p")), "deduction_p")
    elif kind == "vat_threshold":
        t = _nat(inputs.get("turnover_p"), "turnover_p")
        if "over" in outputs:
            eq(f"(vatThreshold {t}).1", _blit(_bool(outputs["over"], "over")), "over")
        if "headroom_p" in outputs:
            eq(f"(vatThreshold {t}).2", str(_nat(outputs["headroom_p"], "headroom_p")), "headroom_p")
    elif kind == "annualise":
        a = _nat(inputs.get("amount_p"), "amount_p")
        m = _nat(inputs.get("months"), "months")
        if m == 0:
            raise ClaimError("months must be positive")
        if "annual_p" in outputs:
            eq(f"annualise {a} {m}", str(_nat(outputs["annual_p"], "annual_p")), "annual_p")
    else:
        raise ClaimError(f"unknown kind {kind!r}; known: {', '.join(KINDS)}")

    if not conj:
        raise ClaimError(f"no checkable output keys for {kind}; got {sorted(outputs)}")
    return " ∧ ".join(conj), years, checked


# ----------------------------------------------------------------------------- running Lean

_ERR = re.compile(r"^(?P<file>.+?\.lean):(?P<line>\d+):(?P<col>\d+): (?P<sev>error|warning): ?(?P<msg>.*)$")
_AX = re.compile(r"'(?P<name>[^']+)' (?:depends on axioms: \[(?P<axioms>[^\]]*)\]|does not depend on any axioms)",
                 re.S)


@dataclass
class _Item:
    name: str
    claim: str
    years: set[str]
    start: int = 0
    end: int = 0


def _render(items: list[_Item]) -> str:
    years = sorted({y for it in items for y in it.years})
    lines = ["import Alfie", "open Alfie", ""]
    table_ranges: dict[str, tuple[int, int, str]] = {}
    for y in years:
        ty = uk_tax.TAX_YEARS[y]
        name = f"table_{ty.lean_name}"
        start = len(lines) + 1
        lines.append(f"theorem {name} : {ty.lean_name} = {ty.lean_literal()} := by decide")
        lines.append(f"#print axioms {name}")
        table_ranges[y] = (start, len(lines), name)
    lines.append("")
    for it in items:
        it.start = len(lines) + 1
        lines.append(f"theorem {it.name} : {it.claim} := by decide")
        lines.append(f"#print axioms {it.name}")
        it.end = len(lines)
    _render.table_ranges = table_ranges  # type: ignore[attr-defined]
    return "\n".join(lines) + "\n"


def _run_lean(path: Path) -> tuple[int, str, int]:
    t0 = time.monotonic()
    try:
        r = subprocess.run([str(_lake()), "env", str(Path(config.settings.lean_bin).expanduser()), str(path)],
                           cwd=config.settings.lean_project, capture_output=True, text=True,
                           timeout=LEAN_TIMEOUT_S)
        code, out = r.returncode, r.stdout + r.stderr
    except subprocess.TimeoutExpired:
        code, out = 124, f"lean timed out after {LEAN_TIMEOUT_S}s"
    return code, out, int((time.monotonic() - t0) * 1000)


def _check_file(items: list[_Item], path: Path) -> tuple[dict[str, tuple[bool, list[str], str]], int, str]:
    """Write, run and judge one Lean file. Returns per-item (verified, axioms, log)."""
    source = _render(items)
    table_ranges: dict[str, tuple[int, int, str]] = _render.table_ranges  # type: ignore[attr-defined]
    if FORBIDDEN.search(source):
        msg = "generated source contains a forbidden tactic (sorry/admit/native_decide); refused"
        return {it.name: (False, [], msg) for it in items}, 0, msg
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source)
    if not lean_available():
        return {it.name: (False, [], "lean unavailable") for it in items}, 0, "lean unavailable"
    built, blog = ensure_built()
    if not built:
        msg = "Alfie library failed to build:\n" + blog
        return {it.name: (False, [], msg) for it in items}, 0, msg
    code, out, ms = _run_lean(path)

    errors: list[tuple[int, str]] = []
    unattributed: list[str] = []
    all_ranges = [(it.start, it.end) for it in items] + [(a, b) for a, b, _ in table_ranges.values()]
    current: list | None = None
    for line in out.splitlines():
        m = _ERR.match(line.strip())
        if m:
            current = None
            if m.group("sev") == "error":
                ln = int(m.group("line"))
                current = [ln, m.group("msg")]
                errors.append(current)  # type: ignore[arg-type]
                if not any(a <= ln <= b for a, b in all_ranges):
                    unattributed.append(line)
        elif current is not None and not line.startswith("'"):
            current[1] = (current[1] + " " + line.strip()).strip()[:1200]
        else:
            current = None
    if code != 0 and not errors:
        unattributed.append(out[-2000:] or f"lean exited with code {code}")

    axioms: dict[str, list[str]] = {}
    for m in _AX.finditer(out):
        ax = m.group("axioms")
        axioms[m.group("name")] = [a.strip() for a in ax.split(",") if a.strip()] if ax is not None else []

    def judge(name: str, start: int, end: int) -> tuple[bool, list[str], str]:
        errs = [f"line {ln}: {msg}" for ln, msg in errors if start <= ln <= end]
        ax = axioms.get(name)
        problems = list(errs)
        if unattributed:
            problems.append("file-level error: " + " | ".join(unattributed)[:1500])
        if ax is None:
            problems.append("no axiom report from Lean")
        elif not set(ax) <= ALLOWED_AXIOMS:
            problems.append(f"uses disallowed axioms: {sorted(set(ax) - ALLOWED_AXIOMS)}")
        ok = not problems
        log = "kernel-checked by `decide`; axioms: " + (", ".join(ax) if ax else "none") if ok else "; ".join(problems)
        return ok, ax or [], log

    tables = {y: judge(n, a, b) for y, (a, b, n) in table_ranges.items()}
    result: dict[str, tuple[bool, list[str], str]] = {}
    for it in items:
        ok, ax, log = judge(it.name, it.start, it.end)
        for y in sorted(it.years):
            t_ok, _, t_log = tables[y]
            if not t_ok:
                ok = False
                log = f"Lean rule table {y} does not match the Python table: {t_log}; " + log
        result[it.name] = (ok, ax, log)
    return result, ms, out


# ----------------------------------------------------------------------------- public API


def _new_cert_id() -> str:
    return "cert_" + uuid.uuid4().hex[:12]


def _persist(c: Certificate, label: str = "") -> None:
    with store.db() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO certificates (id, kind, label, claim, inputs, outputs, checked_keys, verified,"
            " lean_file, axioms, checked_at, duration_ms, log, rules_version) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (c.id, c.kind, label, c.claim, store.dumps(c.inputs), store.dumps(c.outputs), store.dumps(c.checked_keys),
             int(c.verified), c.lean_file, store.dumps(c.axioms), c.checked_at, c.duration_ms, c.log[:8000],
             c.rules_version),
        )


def certify_many(items: list[tuple[str, dict, dict]]) -> list[Certificate]:
    """Check many claims with ONE generated Lean file and ONE Lean run."""
    if not items:
        return []
    certs: list[Certificate] = []
    lean_items: list[_Item] = []
    for kind, inputs, outputs in items:
        cid = _new_cert_id()
        try:
            claim, years, checked = build_claim(kind, inputs, outputs)
        except ClaimError as e:
            certs.append(Certificate(cid, kind, "", inputs, outputs, False, "", [], time.time(), 0,
                                     f"claim rejected: {e}", uk_tax.RULES_VERSION))
            continue
        lean_items.append(_Item(name=cid, claim=claim, years=years))
        certs.append(Certificate(cid, kind, claim, inputs, outputs, False, "", [], 0.0, 0, "",
                                 uk_tax.RULES_VERSION, checked))
    if lean_items:
        fname = (lean_items[0].name if len(items) == 1 else "batch_" + uuid.uuid4().hex[:12]) + ".lean"
        path = config.settings.certs_dir / fname
        results, ms, _ = _check_file(lean_items, path)
        for c in certs:
            if c.id in results:
                ok, ax, log = results[c.id]
                c.verified, c.axioms, c.log = ok, ax, log
                c.lean_file, c.duration_ms, c.checked_at = str(path), ms, time.time()
    for c, (kind, inputs, outputs) in zip(certs, items):
        _persist(c, label=str(inputs.get("label", "")) if isinstance(inputs, dict) else "")
    return certs


def certify(kind: str, inputs: dict, outputs: dict) -> Certificate:
    return certify_many([(kind, inputs, outputs)])[0]


def certify_sum(label: str, items_p: list[int], total_p: int) -> Certificate:
    return certify("sum", {"label": label, "items_p": list(items_p)}, {"total_p": total_p})


def _row(r: dict) -> dict:
    out = dict(r)
    for k in ("inputs", "outputs", "checked_keys", "axioms"):
        out[k] = store.loads(out.get(k))
    out["verified"] = bool(out.get("verified"))
    if out.get("reverify_ok") is not None:
        out["reverify_ok"] = bool(out["reverify_ok"])
    return out


def get_certificate(cert_id: str) -> dict | None:
    r = store.one("SELECT * FROM certificates WHERE id=?", (cert_id,))
    return _row(r) if r else None


def lean_source(cert: dict) -> str:
    p = Path(cert.get("lean_file") or "")
    try:
        return p.read_text() if p.is_file() else ""
    except Exception:
        return ""


def list_certificates(limit: int = 100) -> list[dict]:
    return [_row(r) for r in store.rows("SELECT * FROM certificates ORDER BY checked_at DESC LIMIT ?", (limit,))]


def reverify_all(batch_size: int = 300) -> dict:
    """Re-check every stored certificate against the current Lean library and rule tables."""
    t0 = time.monotonic()
    rows = store.rows("SELECT * FROM certificates WHERE verified=1")
    summary: dict[str, Any] = {"total": len(rows), "ok": 0, "failed": [], "stale_rules": 0,
                               "rules_version": uk_tax.RULES_VERSION, "lean_available": lean_available()}
    if not rows:
        summary["duration_ms"] = 0
        return summary
    stamp = time.strftime("%Y%m%d-%H%M%S")
    for i in range(0, len(rows), batch_size):
        chunk = rows[i:i + batch_size]
        items: list[_Item] = []
        bad: dict[str, str] = {}
        for r in chunk:
            if r.get("rules_version") != uk_tax.RULES_VERSION:
                summary["stale_rules"] += 1
            try:
                claim, years, _ = build_claim(r["kind"], store.loads(r["inputs"]), store.loads(r["outputs"]))
                items.append(_Item(name=r["id"], claim=claim, years=years))
            except ClaimError as e:
                bad[r["id"]] = str(e)
        results: dict[str, tuple[bool, list[str], str]] = {}
        if items:
            path = config.settings.certs_dir / "reverify" / f"{stamp}-{i // batch_size}.lean"
            results, _, _ = _check_file(items, path)
        with store.db() as conn:
            for r in chunk:
                ok = r["id"] not in bad and results.get(r["id"], (False,))[0]
                conn.execute("UPDATE certificates SET reverified_at=?, reverify_ok=? WHERE id=?",
                             (time.time(), int(ok), r["id"]))
                if ok:
                    summary["ok"] += 1
                else:
                    summary["failed"].append({"id": r["id"], "why": bad.get(r["id"]) or results.get(r["id"], (0, 0, "?"))[2][:300]})
    summary["duration_ms"] = int((time.monotonic() - t0) * 1000)
    return summary


def stats() -> dict:
    r = store.one(
        "SELECT COUNT(*) AS total, SUM(verified) AS verified, SUM(CASE WHEN reverify_ok=0 THEN 1 ELSE 0 END) AS reverify_failed,"
        " MAX(reverified_at) AS last_reverified FROM certificates"
    ) or {}
    return {k: (v or 0) for k, v in r.items()} | {"rules_version": uk_tax.RULES_VERSION,
                                                  "lean_available": lean_available()}
