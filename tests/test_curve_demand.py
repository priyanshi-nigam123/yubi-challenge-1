import math
from datetime import date
from decimal import Decimal as D

import pytest

from bondengine.curve import ZeroCurve, dirty_price_on_curve, solve_z_spread
from bondengine.demand import (demand_after_price_change, fit_constant_elasticity, fit_linear_demand)
from bondengine.pricing import accrual_context
from bondengine.termsheet import Bond


def test_curve_interpolation_and_flat_extrapolation():
    c = ZeroCurve([1, 5], [0.02, 0.04])
    assert c.zero(0.1) == 0.02 and c.zero(10) == 0.04
    assert abs(c.zero(3) - 0.03) < 1e-15
    assert abs(c.discount(2) - math.exp(-c.zero(2) * 2)) < 1e-15


def test_curve_validation():
    with pytest.raises(ValueError):
        ZeroCurve([1, 1], [0.01, 0.02])


def test_zero_coupon_on_flat_curve_matches_closed_form():
    b = Bond("Z", D(0), 1, date(2020, 1, 1), date(2031, 1, 1))
    s = date(2026, 1, 1)
    c = ZeroCurve([1.0], [0.03])
    t = (b.maturity_date - s).days / 365
    assert abs(dirty_price_on_curve(b, s, c) - 100 * math.exp(-0.03 * t)) < 1e-9


def test_z_spread_round_trip():
    b = Bond("S", D("0.05"), 2, date(2020, 1, 1), date(2031, 1, 1))
    s = date(2026, 3, 1)
    c = ZeroCurve([0.5, 2, 10], [0.02, 0.03, 0.045])
    clean = dirty_price_on_curve(b, s, c, 0.0125) - float(accrual_context(b, s).accrued)
    assert abs(solve_z_spread(b, s, c, clean) - 0.0125) < 1e-10


def test_constant_elasticity_recovered_exactly():
    prices = [90, 95, 100, 105, 110]
    qty = [1000 * (p / 100) ** -2.5 for p in prices]
    fit = fit_constant_elasticity(prices, qty)
    assert abs(fit.elasticity - 2.5) < 1e-9 and fit.r2 > 1 - 1e-12
    assert fit.classify() == "elastic"
    assert abs(fit.demand(100) - 1000) < 1e-6


def test_linear_demand_revenue_max_is_unit_elastic():
    prices = [80, 90, 100, 110]
    qty = [500 - 3 * p for p in prices]
    d = fit_linear_demand(prices, qty)
    p_star = d.revenue_maximising_price()
    assert abs(p_star - 500 / 6) < 1e-9
    assert abs(d.elasticity_at(p_star) - 1) < 1e-9


def test_demand_response_and_input_validation():
    assert abs(demand_after_price_change(100, 100, 99, 2.0) - 100 * 0.99 ** -2) < 1e-9
    with pytest.raises(ValueError):
        fit_constant_elasticity([100, 101], [0, 5])
    with pytest.raises(ValueError):
        fit_linear_demand([1, 2, 3], [1, 2, 3])
