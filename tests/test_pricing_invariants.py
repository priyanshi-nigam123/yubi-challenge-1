from datetime import date
from decimal import Decimal as D, localcontext

import pytest
from hypothesis import given, strategies as st

from bondengine.daycount import DayCount
from bondengine.errors import MaturedBondError, SolverError
from bondengine.pricing import (CTX, accrual_context, cash_flow_table, price_from_yield, solve_ytm)
from bondengine.risk import risk_measures
from bondengine.termsheet import Bond
from conftest import bonds_and_settlement, yields


# ---------- external oracle: Microsoft Excel documentation examples ----------
def test_matches_excel_price_example(excel_bond):
    r = price_from_yield(excel_bond, date(2008, 2, 15), D("0.065"))
    assert abs(r.clean - D("94.63436162")) < D("1e-8")
    assert r.accrued == D("1.4375")


def test_matches_excel_yield_example():
    b = Bond("XL2", D("0.0575"), 2, date(2006, 11, 15), date(2016, 11, 15), DayCount.THIRTY_360_US)
    assert abs(solve_ytm(b, date(2008, 2, 15), D("95.04287")).ytm - D("0.065")) < D("1e-7")


# ---------- hand-computable closed forms ----------
def test_par_bond_prices_at_100_on_coupon_date():
    b = Bond("P", D("0.06"), 2, date(2020, 6, 30), date(2030, 6, 30))
    r = price_from_yield(b, date(2026, 6, 30), D("0.06"))
    assert abs(r.clean - 100) < D("1e-30") and r.accrued == 0


def test_zero_coupon_closed_form():
    b = Bond("Z", D(0), 2, date(2020, 1, 1), date(2030, 1, 1))
    r = price_from_yield(b, date(2025, 1, 1), D("0.04"))
    with localcontext(CTX):
        assert abs(r.clean - 100 / D("1.02") ** 10) < D("1e-40")


def test_last_coupon_period_uses_simple_interest():
    b = Bond("L", D("0.05"), 2, date(2020, 1, 15), date(2026, 1, 15), DayCount.THIRTY_360_US)
    s = date(2025, 10, 15)           # exactly half a period (90/180) before maturity
    r = price_from_yield(b, s, D("0.04"))
    with localcontext(CTX):
        expected_dirty = D("102.5") / (1 + D("0.5") * D("0.04") / 2)
        assert abs(r.dirty - expected_dirty) < D("1e-40")


def test_cash_flow_table_sums_and_adjusts_dates(excel_bond):
    s = date(2008, 2, 15)
    cfs = cash_flow_table(excel_bond, s)
    assert len(cfs) == 20
    assert cfs[-1].amount == D("102.875") and cfs[0].amount == D("2.875")
    assert all(c.payment_date.weekday() < 5 for c in cfs)
    assert [c.periods for c in cfs][:2] == [accrual_context(excel_bond, s).w + i for i in range(2)]


def test_matured_bond_raises(excel_bond):
    with pytest.raises(MaturedBondError):
        price_from_yield(excel_bond, date(2017, 11, 15), D("0.05"))


def test_unreachable_price_raises_solver_error(excel_bond):
    with pytest.raises(SolverError):
        solve_ytm(excel_bond, date(2008, 2, 15), D("1e30"))


def test_negative_yield_supported():
    b = Bond("N", D("0.01"), 1, date(2020, 1, 1), date(2030, 1, 1))
    r = price_from_yield(b, date(2025, 1, 1), D("-0.005"))
    assert r.clean > 100
    assert abs(solve_ytm(b, date(2025, 1, 1), r.clean).ytm - D("-0.005")) < D("1e-15")


# ---------- property-based invariants (hypothesis) ----------
@given(bonds_and_settlement(), yields)
def test_round_trip_price_yield(bs, y):
    bond, s = bs
    p = price_from_yield(bond, s, y)
    assert abs(solve_ytm(bond, s, p.clean).ytm - y) < D("1e-12")


@given(bonds_and_settlement(), yields, st.integers(1, 200))
def test_price_strictly_decreasing_in_yield(bs, y, bump_bp):
    bond, s = bs
    lo = price_from_yield(bond, s, y).dirty
    hi = price_from_yield(bond, s, y + D(bump_bp) / D(10000)).dirty
    assert hi < lo


@given(bonds_and_settlement(), yields)
def test_dirty_equals_clean_plus_accrued_and_accrued_bounded(bs, y):
    bond, s = bs
    r = price_from_yield(bond, s, y)
    with localcontext(CTX):
        assert abs(r.dirty - (r.clean + r.accrued)) < D("1e-45")   # equality up to 50-digit rounding
    ctx = accrual_context(bond, s)
    assert 0 <= r.accrued <= bond.coupon_per_period * D("1.02")  # ACT/360 accrues 365/360 or 366/360
    assert 0 <= ctx.w <= 1


@given(bonds_and_settlement())
def test_par_bond_has_zero_spread_between_coupon_and_yield(bs):
    bond, s = bs
    ctx = accrual_context(bond, s)
    if len(ctx.remaining) < 2 or ctx.A != 0:
        return
    r = price_from_yield(bond, s, bond.coupon_rate)
    assert abs(r.clean - 100) < D("1e-20")


@given(bonds_and_settlement(), yields)
def test_pricing_is_deterministic(bs, y):
    bond, s = bs
    assert price_from_yield(bond, s, y) == price_from_yield(bond, s, y)


# ---------- risk ----------
@given(bonds_and_settlement(), st.integers(0, 2000).map(lambda b: D(b) / D(10000)))
def test_analytic_dv01_matches_finite_difference(bs, y):
    bond, s = bs
    h = D("0.0001")
    num = (price_from_yield(bond, s, y - h).dirty - price_from_yield(bond, s, y + h).dirty) / 2
    an = risk_measures(bond, s, y).dv01
    assert abs(an - num) <= max(D("1e-5") * an, D("1e-9"))


@given(bonds_and_settlement(), st.integers(0, 2000).map(lambda b: D(b) / D(10000)))
def test_convexity_matches_second_difference_and_is_positive(bs, y):
    bond, s = bs
    h = D("0.0005")
    p0 = price_from_yield(bond, s, y).dirty
    num = (price_from_yield(bond, s, y + h).dirty + price_from_yield(bond, s, y - h).dirty - 2 * p0) / (h * h) / p0
    cvx = risk_measures(bond, s, y).convexity
    assert cvx > 0
    assert abs(cvx - num) <= max(D("1e-3") * cvx, D("1e-6"))


def test_zero_coupon_macaulay_duration_equals_maturity():
    b = Bond("Z", D(0), 2, date(2020, 1, 1), date(2030, 1, 1))
    m = risk_measures(b, date(2025, 1, 1), D("0.05"))
    with localcontext(CTX):
        assert abs(m.macaulay - 5) < D("1e-40")
        assert abs(m.modified - 5 / D("1.025")) < D("1e-40")


@given(bonds_and_settlement())
def test_modified_duration_below_macaulay_and_below_maturity(bs):
    bond, s = bs
    m = risk_measures(bond, s, D("0.05"))
    assert 0 <= m.modified <= m.macaulay <= D((bond.maturity_date - s).days) / D(360) + D(1)


def test_regression_act360_long_period_has_nonnegative_w_and_monotone_price():
    """Found by hypothesis stress run: ACT/360 annual bond one week before maturity."""
    b = Bond("R", D(0), 1, date(2000, 1, 1), date(2011, 1, 1), DayCount.ACT_360)
    s = date(2010, 12, 27)
    assert 0 <= accrual_context(b, s).w <= 1
    assert price_from_yield(b, s, D("0.05")).dirty < price_from_yield(b, s, D("0.0")).dirty
