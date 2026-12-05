/-!
# Alfie: UK tax and accounting rules as executable Lean definitions

Conventions (mirrored exactly by `alfie/rules/uk_tax.py`):

* All money is `Nat` **pence**. Rates are **basis points** (1 bp = 0.01%).
* `bp amount rate = amount * rate / 10000` with **floor** division (Nat `/`).
  Every percentage in this file goes through `bp`, so rounding is always
  "round down to the penny", applied once per band.
* `a - b` on `Nat` saturates at 0. The rules use that deliberately
  (e.g. the Personal Allowance taper and "income above the allowance").
* Signed amounts (refunds, differences) use `Int`.

Rule source: Keane & Keith pack `reference/rates.md`, which cites GOV.UK.
-/

namespace Alfie

/-- One tax year's Income Tax parameters (England, Wales and Northern Ireland). -/
structure TaxYear where
  pa : Nat                  -- standard Personal Allowance
  taperThreshold : Nat      -- adjusted net income above which the allowance tapers
  basicBand : Nat           -- width of the basic-rate band (taxable income)
  additionalThreshold : Nat -- taxable income above which the additional rate applies
  basicBp : Nat             -- non-savings, non-property rates
  higherBp : Nat
  additionalBp : Nat
  propBasicBp : Nat         -- property income rates
  propHigherBp : Nat
  propAdditionalBp : Nat
  creditBp : Nat            -- residential finance-cost tax credit (Section 24)
  deriving DecidableEq, Repr

/-- 2026-27: property income taxed at 20/40/45, finance-cost credit 20%. -/
def y2026_27 : TaxYear :=
  { pa := 1257000, taperThreshold := 10000000, basicBand := 3770000,
    additionalThreshold := 12514000,
    basicBp := 2000, higherBp := 4000, additionalBp := 4500,
    propBasicBp := 2000, propHigherBp := 4000, propAdditionalBp := 4500,
    creditBp := 2000 }

/-- 2027-28 (from 6 April 2027): property income rates 22/42/47, credit 22%. -/
def y2027_28 : TaxYear :=
  { pa := 1257000, taperThreshold := 10000000, basicBand := 3770000,
    additionalThreshold := 12514000,
    basicBp := 2000, higherBp := 4000, additionalBp := 4500,
    propBasicBp := 2200, propHigherBp := 4200, propAdditionalBp := 4700,
    creditBp := 2200 }

/-- `amount × rate` in basis points, rounded down to the penny. -/
def bp (amount rate : Nat) : Nat := amount * rate / 10000

/-- Personal Allowance after the taper: reduced by £1 for every £2 of adjusted
net income over the threshold (floor), never below zero. -/
def personalAllowance (ty : TaxYear) (ani : Nat) : Nat :=
  ty.pa - (ani - ty.taperThreshold) / 2

/-- Length of the overlap of `[lo, hi)` with `[a, b)`. -/
def overlap (lo hi a b : Nat) : Nat := min hi b - max lo a

/-- Tax on the slice `[lo, hi)` of taxable income, band by band. -/
structure SliceTax where
  basicSlice : Nat
  basicTax : Nat
  higherSlice : Nat
  higherTax : Nat
  additionalSlice : Nat
  additionalTax : Nat
  deriving DecidableEq, Repr

def SliceTax.total (s : SliceTax) : Nat := s.basicTax + s.higherTax + s.additionalTax

def sliceTax (ty : TaxYear) (rb rh ra lo hi : Nat) : SliceTax :=
  let b := overlap lo hi 0 ty.basicBand
  let h := overlap lo hi ty.basicBand ty.additionalThreshold
  let a := hi - max lo ty.additionalThreshold
  { basicSlice := b, basicTax := bp b rb,
    higherSlice := h, higherTax := bp h rh,
    additionalSlice := a, additionalTax := bp a ra }

/-- Income Tax on non-savings, non-property income (e.g. employment). -/
def incomeTax (ty : TaxYear) (income : Nat) : Nat :=
  (sliceTax ty ty.basicBp ty.higherBp ty.additionalBp 0
    (income - personalAllowance ty income)).total

/-- The base the finance-cost credit is computed on: the lowest of finance
costs, property profit, and adjusted total income above the Personal Allowance. -/
def financeCreditBase (ty : TaxYear) (emp prop fc : Nat) : Nat :=
  min fc (min prop (emp + prop - personalAllowance ty (emp + prop)))

def financeCredit (ty : TaxYear) (emp prop fc : Nat) : Nat :=
  bp (financeCreditBase ty emp prop fc) ty.creditBp

structure PropertyTaxResult where
  personalAllowance : Nat
  taxEmploymentOnly : Nat
  taxTotalBeforeCredit : Nat
  financeCredit : Nat
  extraTax : Nat
  basicSlice : Nat
  basicTax : Nat
  higherSlice : Nat
  higherTax : Nat
  additionalSlice : Nat
  additionalTax : Nat
  deriving DecidableEq, Repr

/-- Extra Income Tax caused by property profit stacked on top of employment
income. The allowance (tapered on total income) is used by employment income
first. The finance-cost credit reduces tax but never below the
employment-only figure (Nat subtraction saturates at 0). -/
def propertyTax (ty : TaxYear) (emp prop fc : Nat) : PropertyTaxResult :=
  let pa := personalAllowance ty (emp + prop)
  let empTaxable := emp - pa
  let propTaxable := prop - (pa - emp)
  let empSlice := sliceTax ty ty.basicBp ty.higherBp ty.additionalBp 0 empTaxable
  let propSlice := sliceTax ty ty.propBasicBp ty.propHigherBp ty.propAdditionalBp
    empTaxable (empTaxable + propTaxable)
  let before := empSlice.total + propSlice.total
  let empOnly := incomeTax ty emp
  let credit := financeCredit ty emp prop fc
  { personalAllowance := pa,
    taxEmploymentOnly := empOnly,
    taxTotalBeforeCredit := before,
    financeCredit := credit,
    extraTax := before - credit - empOnly,
    basicSlice := propSlice.basicSlice, basicTax := propSlice.basicTax,
    higherSlice := propSlice.higherSlice, higherTax := propSlice.higherTax,
    additionalSlice := propSlice.additionalSlice, additionalTax := propSlice.additionalTax }

/-- Self Assessment payments on account for the next year.
`liability` is last year's TOTAL Income Tax liability, `atSource` the part
deducted at source (PAYE). The Self Assessment amount is `liability - atSource`.
None are due if that amount is under £1,000 or more than 80% of the liability
was collected at source; otherwise two instalments of half the Self Assessment
amount each, rounded down to the penny (an odd penny falls into the balancing
payment). -/
def paymentsOnAccount (liability atSource : Nat) : Bool × Nat :=
  if liability - atSource < 100000 then (false, 0)
  else if atSource * 100 > liability * 80 then (false, 0)
  else (true, (liability - atSource) / 2)

/-- Letting agent fee: `rate` of rent, then VAT at `vat` on the fee. -/
def lettingFee (rent rate vat : Nat) : Nat × Nat × Nat :=
  let fee := bp rent rate
  let v := bp fee vat
  (fee, v, fee + v)

/-- Tenancy deposit not protected in time: a court can order 1× to 3× the deposit. -/
def depositPenalty (deposit : Nat) : Nat × Nat := (deposit, 3 * deposit)

/-! ## Calendar arithmetic (proleptic Gregorian, H. Hinnant's algorithm, in Nat) -/

/-- Day number with day 0 = 0000-03-01. Valid for year ≥ 1. -/
def daysFromCivil (y m d : Nat) : Nat :=
  let y' := if m ≤ 2 then y - 1 else y
  let era := y' / 400
  let yoe := y' - era * 400
  let mp := if m > 2 then m - 3 else m + 9
  let doy := (153 * mp + 2) / 5 + d - 1
  let doe := yoe * 365 + yoe / 4 - yoe / 100 + doy
  era * 146097 + doe

def civilFromDays (z : Nat) : Nat × Nat × Nat :=
  let era := z / 146097
  let doe := z - era * 146097
  let yoe := (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365
  let y := yoe + era * 400
  let doy := doe - (365 * yoe + yoe / 4 - yoe / 100)
  let mp := (5 * doy + 2) / 153
  let d := doy - (153 * mp + 2) / 5 + 1
  let m := if mp < 10 then mp + 3 else mp - 9
  (if m ≤ 2 then y + 1 else y, m, d)

def addDays (date : Nat × Nat × Nat) (n : Nat) : Nat × Nat × Nat :=
  civilFromDays (daysFromCivil date.1 date.2.1 date.2.2 + n)

/-- Deposits must be protected within 30 days of receipt. -/
def depositDeadline (received : Nat × Nat × Nat) : Nat × Nat × Nat := addDays received 30

/-! ## Ledger arithmetic -/

def sumInt (xs : List Int) : Int := xs.foldr (· + ·) 0

def difference (a b : Int) : Int := a - b

/-! ## Instalments and rent -/

/-- Split `total` into `parts` equal instalments, rounding each UP to the penny
so the instalments always cover the total. -/
def splitEach (total parts : Nat) : Nat := (total + parts - 1) / parts

/-- `weeks` of rent for a monthly rent: monthly × 12 × weeks / 52, rounded half up
to the penny. -/
def weeksRent (monthly weeks : Nat) : Nat := (monthly * 12 * weeks * 2 + 52) / 104

/-! ## Business taxes (reference/rates.md sections 2, 3, 4 and 6) -/

/-- Class 4 National Insurance for 2026-27: 6% of profit between £12,570 and £50,270, 2% above. -/
def class4Nic (profit : Nat) : Nat :=
  bp (min profit 5027000 - 1257000) 600 + bp (profit - 5027000) 200

/-- Corporation Tax, one company, 12-month period, financial year 2026: 19% up to £50,000; 25% from
£250,000; in between 25% less marginal relief of 3/200 × (£250,000 − profit). -/
def corporationTax (profit : Nat) : Nat :=
  if profit ≤ 5000000 then bp profit 1900
  else if 25000000 ≤ profit then bp profit 2500
  else bp profit 2500 - 3 * (25000000 - profit) / 200

/-- The VAT inside a VAT-inclusive amount (20% is the familiar 1/6 fraction). -/
def vatFromGross (gross rate : Nat) : Nat := gross * rate / (10000 + rate)

/-- VAT to pay: output VAT less input VAT. Negative is a repayment. -/
def vatDue (output input : Nat) : Int := (output : Int) - (input : Int)

/-- Construction Industry Scheme: tax taken off a subcontractor's labour. -/
def cisDeduction (labour rate : Nat) : Nat := bp labour rate

/-- VAT registration test against the £90,000 threshold: (over?, headroom left). -/
def vatThreshold (turnover : Nat) : Bool × Nat := (decide (9000000 < turnover), 9000000 - turnover)

/-- Scale an amount seen over `months` months to a full year, rounded down. -/
def annualise (amount months : Nat) : Nat := amount * 12 / months

end Alfie
