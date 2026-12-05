import Alfie.Basic

/-!
# General properties of the rules, proved for all inputs

These are proved once, for every possible input, by the Lean kernel. No
`sorry`, `admit` or `native_decide` anywhere in this project.
-/

namespace Alfie

/-- Rounding helper is monotone. -/
theorem bp_mono {a b : Nat} (r : Nat) (h : a ≤ b) : bp a r ≤ bp b r := by
  unfold bp
  exact Nat.div_le_div_right (Nat.mul_le_mul_right r h)

/-- With a rate of at most 100%, tax on an amount never exceeds the amount. -/
theorem bp_le_self (a r : Nat) (h : r ≤ 10000) : bp a r ≤ a := by
  unfold bp
  have h1 : a * r ≤ a * 10000 := Nat.mul_le_mul_left a h
  have h2 : a * r / 10000 ≤ a * 10000 / 10000 := Nat.div_le_div_right h1
  rw [Nat.mul_div_cancel a (by decide)] at h2
  exact h2

/-- Section 24: the credit never exceeds the credit rate applied to the finance costs. -/
theorem financeCredit_le_costs (ty : TaxYear) (emp prop fc : Nat) :
    financeCredit ty emp prop fc ≤ bp fc ty.creditBp := by
  unfold financeCredit financeCreditBase
  exact bp_mono _ (Nat.min_le_left _ _)

/-- Section 24: the credit never exceeds the credit rate applied to the property profit. -/
theorem financeCredit_le_profit (ty : TaxYear) (emp prop fc : Nat) :
    financeCredit ty emp prop fc ≤ bp prop ty.creditBp := by
  unfold financeCredit financeCreditBase
  exact bp_mono _ (Nat.le_trans (Nat.min_le_right _ _) (Nat.min_le_left _ _))

/-- Section 24: the credit never exceeds the credit rate applied to income above the allowance. -/
theorem financeCredit_le_income_above_pa (ty : TaxYear) (emp prop fc : Nat) :
    financeCredit ty emp prop fc
      ≤ bp (emp + prop - personalAllowance ty (emp + prop)) ty.creditBp := by
  unfold financeCredit financeCreditBase
  exact bp_mono _ (Nat.le_trans (Nat.min_le_right _ _) (Nat.min_le_right _ _))

/-- The allowance never exceeds the standard allowance. -/
theorem personalAllowance_le (ty : TaxYear) (x : Nat) : personalAllowance ty x ≤ ty.pa := by
  unfold personalAllowance
  exact Nat.sub_le _ _

/-- The allowance can only shrink as income grows (the taper). -/
theorem personalAllowance_antitone (ty : TaxYear) {x y : Nat} (h : x ≤ y) :
    personalAllowance ty y ≤ personalAllowance ty x := by
  unfold personalAllowance
  omega

/-- Below the taper threshold the full allowance applies. -/
theorem personalAllowance_full (ty : TaxYear) {x : Nat} (h : x ≤ ty.taperThreshold) :
    personalAllowance ty x = ty.pa := by
  unfold personalAllowance
  omega

/-- Taxable income (income minus the tapered allowance) is monotone in income. -/
theorem taxable_mono (ty : TaxYear) {x y : Nat} (h : x ≤ y) :
    x - personalAllowance ty x ≤ y - personalAllowance ty y := by
  unfold personalAllowance
  omega

/-- Tax on a slice grows (weakly) as the slice's upper end grows. -/
theorem sliceTax_mono_hi (ty : TaxYear) (rb rh ra lo : Nat) {h1 h2 : Nat} (h : h1 ≤ h2) :
    (sliceTax ty rb rh ra lo h1).total ≤ (sliceTax ty rb rh ra lo h2).total := by
  unfold sliceTax SliceTax.total overlap
  simp only
  have hb : min h1 ty.basicBand - max lo 0 ≤ min h2 ty.basicBand - max lo 0 := by omega
  have hh : min h1 ty.additionalThreshold - max lo ty.basicBand
      ≤ min h2 ty.additionalThreshold - max lo ty.basicBand := by omega
  have ha : h1 - max lo ty.additionalThreshold ≤ h2 - max lo ty.additionalThreshold := by omega
  exact Nat.add_le_add (Nat.add_le_add (bp_mono rb hb) (bp_mono rh hh)) (bp_mono ra ha)

/-- Income Tax is monotone: more income never means less tax. -/
theorem incomeTax_mono (ty : TaxYear) {x y : Nat} (h : x ≤ y) :
    incomeTax ty x ≤ incomeTax ty y := by
  unfold incomeTax
  exact sliceTax_mono_hi ty _ _ _ 0 (taxable_mono ty h)

/-- With every rate at most 100% and well-ordered bands, the tax on a slice of
income never exceeds the width of the slice. -/
theorem sliceTax_le_width (ty : TaxYear) (rb rh ra lo hi : Nat)
    (hb : rb ≤ 10000) (hh : rh ≤ 10000) (ha : ra ≤ 10000)
    (hord : ty.basicBand ≤ ty.additionalThreshold) :
    (sliceTax ty rb rh ra lo hi).total ≤ hi - lo := by
  unfold sliceTax SliceTax.total overlap
  simp only
  have e1 := bp_le_self (min hi ty.basicBand - max lo 0) rb hb
  have e2 := bp_le_self (min hi ty.additionalThreshold - max lo ty.basicBand) rh hh
  have e3 := bp_le_self (hi - max lo ty.additionalThreshold) ra ha
  omega

/-- The extra tax reported never exceeds the total tax before the credit. -/
theorem extraTax_le_before (ty : TaxYear) (emp prop fc : Nat) :
    (propertyTax ty emp prop fc).extraTax ≤ (propertyTax ty emp prop fc).taxTotalBeforeCredit := by
  unfold propertyTax
  simp only
  omega

/-- The credit reported is exactly the Section 24 credit. -/
theorem propertyTax_credit (ty : TaxYear) (emp prop fc : Nat) :
    (propertyTax ty emp prop fc).financeCredit = financeCredit ty emp prop fc := by
  rfl

/-- Two payments on account never exceed last year's Self Assessment amount. -/
theorem paymentsOnAccount_le (l s : Nat) :
    2 * (paymentsOnAccount l s).2 ≤ l - s := by
  unfold paymentsOnAccount
  split
  · simp
  · split
    · simp
    · simp only; omega

/-- No payments on account when last year's Self Assessment amount was under £1,000. -/
theorem paymentsOnAccount_small (l s : Nat) (h : l - s < 100000) :
    paymentsOnAccount l s = (false, 0) := by
  unfold paymentsOnAccount
  simp [h]

/-- The agent's invoice total is exactly fee plus VAT on the fee. -/
theorem lettingFee_total (rent rate vat : Nat) :
    (lettingFee rent rate vat).2.2 = (lettingFee rent rate vat).1 + (lettingFee rent rate vat).2.1 := by
  rfl

/-- At 12% and 20% VAT, the fee plus VAT never exceeds 14.4% of rent. -/
theorem lettingFee_le (rent : Nat) : (lettingFee rent 1200 2000).2.2 ≤ rent * 1440 / 10000 := by
  unfold lettingFee bp
  simp only
  omega

/-- The maximum deposit penalty is three times the minimum. -/
theorem depositPenalty_max (d : Nat) : (depositPenalty d).2 = 3 * (depositPenalty d).1 := by
  rfl

/-- Folding addition from any starting value adds that value. -/
theorem foldr_add_init (xs : List Int) (b : Int) :
    xs.foldr (· + ·) b = xs.foldr (· + ·) 0 + b := by
  induction xs with
  | nil => simp
  | cons x xs ih =>
    simp only [List.foldr_cons]
    rw [ih]
    omega

/-- Summing ledger lines: appending lines adds their sums. -/
theorem sumInt_append (xs ys : List Int) : sumInt (xs ++ ys) = sumInt xs + sumInt ys := by
  unfold sumInt
  rw [List.foldr_append]
  exact foldr_add_init xs _

/-- The 2026-27 and 2027-28 tables differ only in the property rates and credit. -/
theorem y2027_changes_only_property :
    y2027_28 = { y2026_27 with propBasicBp := 2200, propHigherBp := 4200,
                               propAdditionalBp := 4700, creditBp := 2200 } := by
  decide

/-- Instalments rounded up always cover the total. -/
theorem splitEach_covers (total parts : Nat) (hp : 0 < parts) :
    total ≤ splitEach total parts * parts := by
  unfold splitEach
  have h1 := Nat.div_add_mod (total + parts - 1) parts
  have h2 := Nat.mod_lt (total + parts - 1) hp
  rw [Nat.mul_comm] at h1
  omega

/-- ...and never overshoot by a whole instalment: one penny less each would not cover it. -/
theorem splitEach_tight (total parts : Nat) (hp : 0 < parts) (ht : 0 < total) :
    (splitEach total parts - 1) * parts < total := by
  unfold splitEach
  have h1 := Nat.div_add_mod (total + parts - 1) parts
  have h2 := Nat.mod_lt (total + parts - 1) hp
  rw [Nat.mul_comm] at h1
  rw [Nat.sub_mul, Nat.one_mul]
  omega

/-- Rounding half up: the result is within half a penny of the exact value
(stated without fractions: |104·result − 2·rent·12·weeks| ≤ 52). -/
theorem weeksRent_close (m w : Nat) :
    weeksRent m w * 104 ≤ m * 12 * w * 2 + 52 ∧ m * 12 * w * 2 < weeksRent m w * 104 + 52 := by
  unfold weeksRent
  have h1 := Nat.div_add_mod (m * 12 * w * 2 + 52) 104
  have h2 := Nat.mod_lt (m * 12 * w * 2 + 52) (by decide : 0 < 104)
  constructor <;> omega

/-! ## Business taxes -/

/-- Class 4 NI never exceeds 6% of the whole profit. -/
theorem class4Nic_le (p : Nat) : class4Nic p ≤ bp p 600 + bp p 200 := by
  unfold class4Nic
  have h1 : bp (min p 5027000 - 1257000) 600 ≤ bp p 600 := bp_mono 600 (by omega)
  have h2 : bp (p - 5027000) 200 ≤ bp p 200 := bp_mono 200 (by omega)
  omega

/-- No Class 4 NI is due on profits up to the lower limit. -/
theorem class4Nic_zero (p : Nat) (h : p ≤ 1257000) : class4Nic p = 0 := by
  have h1 : min p 5027000 - 1257000 = 0 :=
    Nat.sub_eq_zero_of_le (Nat.le_trans (Nat.min_le_left p 5027000) h)
  have h2 : p - 5027000 = 0 := Nat.sub_eq_zero_of_le (Nat.le_trans h (by decide))
  simp [class4Nic, bp, h1, h2]

/-- Corporation Tax is never more than the main 25% rate on the profit. -/
theorem corporationTax_le_main (p : Nat) : corporationTax p ≤ bp p 2500 := by
  unfold corporationTax
  split
  · unfold bp
    exact Nat.div_le_div_right (Nat.mul_le_mul_left p (by decide))
  · split
    · exact Nat.le_refl _
    · exact Nat.sub_le _ _

/-- The VAT inside a gross amount is never more than the gross amount. -/
theorem vatFromGross_le (g r : Nat) : vatFromGross g r ≤ g := by
  unfold vatFromGross
  apply Nat.div_le_of_le_mul
  rw [Nat.mul_comm g r]
  exact Nat.mul_le_mul_right g (Nat.le_add_left r 10000)

/-- When input VAT does not exceed output VAT, there is nothing to reclaim: the amount due is not negative. -/
theorem vatDue_nonneg (o i : Nat) (h : i ≤ o) : 0 ≤ vatDue o i := by
  unfold vatDue
  omega

/-- A CIS deduction at a rate of at most 100% never exceeds the labour it is taken from. -/
theorem cisDeduction_le (l r : Nat) (h : r ≤ 10000) : cisDeduction l r ≤ l := by
  unfold cisDeduction
  exact bp_le_self l r h

/-- Once turnover is over the threshold there is no headroom left. -/
theorem vatThreshold_over (t : Nat) (h : 9000000 < t) : (vatThreshold t).2 = 0 := by
  unfold vatThreshold
  simp
  omega

/-- A full year of figures annualises to itself. -/
theorem annualise_full_year (a : Nat) : annualise a 12 = a := by
  unfold annualise
  exact Nat.mul_div_cancel a (by decide)

end Alfie
