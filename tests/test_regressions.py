from datetime import date
from decimal import Decimal as D

from bondengine.daycount import DayCount
from bondengine.pricing import price_from_yield, solve_ytm
from bondengine.termsheet import Bond, BusinessDay


def test_solver_converges_at_exact_zero_yield():
    """Found by the hypothesis stress profile: price 100 on a zero-coupon bond means yield == 0
    exactly; err == 0 used to push the step outside the bracket and bisection never settled."""
    bond = Bond("Z", D(0), 12, date(2000, 1, 1), date(2027, 1, 1), DayCount.THIRTY_360_US, BusinessDay.NONE, False)
    p = price_from_yield(bond, date(2000, 1, 1), D(0))
    assert abs(solve_ytm(bond, date(2000, 1, 1), p.clean).ytm) < D("1e-12")
