"""Hand-checked values for the Python rule mirror (the Lean side is checked in test_lean.py)."""
from __future__ import annotations

from datetime import date

import pytest

from proven.rules import uk_tax as t


def test_property_tax_hand_example_2026_27():
    # Employment £36,000 + property profit £20,000, finance costs £15,000, 2026-27.
    # Allowance £12,570 (income < £100k). Employment uses it first: taxable £23,430.
    # Property slice sits at £23,430..£43,430 of taxable income:
    #   basic band left = 37,700 - 23,430 = 14,270 at 20% = 2,854
    #   higher           = 43,430 - 37,700 =  5,730 at 40% = 2,292   -> 5,146 on property
    # Credit = 20% x min(15,000, 20,000, 56,000 - 12,570 = 43,430) = 3,000.
    # Extra tax = 5,146 - 3,000 = 2,146.
    r = t.property_tax("2026-27", 36_000_00, 20_000_00, 15_000_00)
    assert r.personal_allowance_p == 12_570_00
    assert r.tax_employment_only_p == 4_686_00
    assert r.tax_total_before_credit_p == 4_686_00 + 5_146_00
    assert r.finance_credit_p == 3_000_00
    assert r.extra_tax_p == 2_146_00
    assert r.bands == (("basic", 14_270_00, 2_854_00), ("higher", 5_730_00, 2_292_00), ("additional", 0, 0))


def test_property_tax_2027_28_new_rates():
    # Same inputs, 2027-28: property 22/42, credit 22%; employment rates unchanged.
    r = t.property_tax("2027-28", 36_000_00, 20_000_00, 15_000_00)
    assert r.bands[0] == ("basic", 14_270_00, 3_139_40)
    assert r.bands[1] == ("higher", 5_730_00, 2_406_60)
    assert r.finance_credit_p == 3_300_00
    assert r.extra_tax_p == 3_139_40 + 2_406_60 - 3_300_00


def test_credit_cannot_make_extra_tax_negative():
    r = t.property_tax("2026-27", 36_000_00, 1_000_00, 50_000_00)
    assert r.extra_tax_p == 0  # 200 tax on profit, credit capped at 20% x profit = 200


def test_personal_allowance_taper_edges():
    assert t.personal_allowance("2026-27", 100_000_00) == 12_570_00
    # £1 over the threshold: 100p / 2 = 50p less allowance (pence-level floor; HMRC works in whole pounds)
    assert t.personal_allowance("2026-27", 100_001_00) == 12_570_00 - 50
    assert t.personal_allowance("2026-27", 125_139_99) == 1
    assert t.personal_allowance("2026-27", 125_140_00) == 0
    assert t.personal_allowance("2026-27", 500_000_00) == 0


def test_income_tax_values():
    assert t.income_tax("2026-27", 12_570_00) == 0
    assert t.income_tax("2026-27", 50_270_00) == 7_540_00
    # £200k: no allowance; 37,700@20 + 87,440@40 + 74,860@45 = 7,540 + 34,976 + 33,687
    assert t.income_tax("2026-27", 200_000_00) == 76_203_00


def test_payments_on_account_carter_filed_2025_26():
    # Total liability £16,938.74, PAYE £4,686.00 -> SA £12,252.74 -> two of £6,126.37
    assert t.payments_on_account(1_693_874, 468_600) == (True, 612_637)


def test_payments_on_account_thresholds():
    assert t.payments_on_account(10_000_00, 9_000_01) == (False, 0)  # SA amount £999.99
    assert t.payments_on_account(10_000_00, 8_000_01) == (False, 0)  # just over 80% at source
    assert t.payments_on_account(10_000_00, 8_000_00) == (True, 1_000_00)  # exactly 80%: still due
    assert t.payments_on_account(2_000_01, 0) == (True, 1_000_00)  # odd penny floors


def test_letting_fee_and_rent_helpers():
    assert t.letting_fee(2_150_00) == (258_00, 51_60, 309_60)
    assert t.weeks_rent(2_150_00, 5) == 2_480_77
    assert t.split_each(100_001, 3) == 33_334
    assert t.split_each(0, 2) == 0
    with pytest.raises(ValueError):
        t.split_each(10, 0)


def test_deposit_rules():
    assert t.deposit_protection_deadline(date(2026, 10, 3)) == date(2026, 11, 2)
    assert t.deposit_penalty_range(2_480_77) == (2_480_77, 7_442_31)


def test_tax_year_and_mtd_quarters():
    assert t.tax_year_for(date(2026, 4, 5)) == "2025-26"
    assert t.tax_year_for(date(2026, 4, 6)) == "2026-27"
    assert t.mtd_quarter(date(2026, 12, 5)) == (date(2026, 4, 6), date(2027, 1, 5), date(2027, 2, 7))
    assert t.mtd_quarter(date(2026, 4, 6)) == (date(2026, 4, 6), date(2026, 7, 5), date(2026, 8, 7))
    assert t.mtd_quarter(date(2026, 4, 5)) == (date(2025, 4, 6), date(2026, 4, 5), date(2026, 5, 7))


def test_upcoming_changes_and_version():
    ids = [c["id"] for c in t.upcoming_rule_changes(date(2026, 12, 5))]
    assert "property-rates-2027-28" in ids and "finance-credit-2027-28" in ids
    assert t.upcoming_rule_changes(date(2027, 4, 6)) == []
    assert len(t.RULES_VERSION) == 16


def test_rejects_bad_inputs():
    with pytest.raises(ValueError):
        t.property_tax("2026-27", -1, 0, 0)
    with pytest.raises(ValueError):
        t.property_tax("2099-00", 0, 0, 0)
    with pytest.raises(ValueError):
        t.letting_fee(1.5)  # type: ignore[arg-type]
