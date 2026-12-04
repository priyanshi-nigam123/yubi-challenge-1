from datetime import date, timedelta
from decimal import Decimal as D

import pytest
from hypothesis import given, strategies as st

from bondengine.daycount import DayCount, day_count_days, year_fraction
from bondengine.errors import InvalidTermSheetError, MaturedBondError
from bondengine.schedule import adjust, coupon_dates, period_info
from bondengine.termsheet import Bond, BusinessDay


def test_30_360_us_known_values():
    assert day_count_days(date(2007, 1, 30), date(2007, 3, 31), DayCount.THIRTY_360_US) == 60
    assert day_count_days(date(2007, 2, 28), date(2007, 3, 31), DayCount.THIRTY_360_US) == 30  # last-Feb rule
    assert day_count_days(date(2008, 2, 29), date(2008, 8, 31), DayCount.THIRTY_360_US) == 180
    assert day_count_days(date(2007, 1, 31), date(2007, 3, 31), DayCount.THIRTY_360_US) == 60


def test_30e_vs_us_differ_when_end_is_31st_and_start_is_before_30th():
    assert day_count_days(date(2007, 1, 15), date(2007, 3, 31), DayCount.THIRTY_E_360) == 75
    assert day_count_days(date(2007, 1, 15), date(2007, 3, 31), DayCount.THIRTY_360_US) == 76


def test_act_conventions_across_leap_year():
    d1, d2 = date(2024, 1, 1), date(2025, 1, 1)
    assert year_fraction(d1, d2, DayCount.ACT_365F) == D(366) / D(365)
    assert year_fraction(d1, d2, DayCount.ACT_360) == D(366) / D(360)
    assert year_fraction(d1, d2, DayCount.ACT_ACT_ISDA) == D(1)


def test_isda_spans_multiple_years():
    yf = year_fraction(date(2023, 7, 1), date(2025, 7, 1), DayCount.ACT_ACT_ISDA)
    assert abs(yf - D(2)) < D("0.01")


@given(st.dates(date(1990, 1, 1), date(2060, 1, 1)), st.integers(0, 4000), st.integers(0, 4000))
def test_act_year_fraction_additive_and_antisymmetric(a, x, y):
    b, c = a + timedelta(days=x), a + timedelta(days=x + y)
    for dc in (DayCount.ACT_360, DayCount.ACT_365F):
        assert abs(year_fraction(a, b, dc) + year_fraction(b, c, dc) - year_fraction(a, c, dc)) < D("1e-25")
        assert year_fraction(a, c, dc) == -year_fraction(c, a, dc)


def mk(maturity, issue=date(2020, 1, 1), freq=2, **kw):
    return Bond("T", D("0.05"), freq, issue, maturity, **kw)


def test_schedule_month_end_rolls_back_to_feb_end():
    ds = coupon_dates(mk(date(2030, 8, 31), date(2025, 1, 1)))
    assert date(2029, 2, 28) in ds and date(2028, 2, 29) in ds
    assert ds[-1] == date(2030, 8, 31) and ds[0] <= date(2025, 1, 1)


def test_schedule_without_eom_keeps_day_anchor():
    ds = coupon_dates(mk(date(2030, 8, 30), date(2025, 1, 1), end_of_month=False))
    assert date(2029, 2, 28) in ds and date(2029, 8, 30) in ds


def test_schedule_is_strictly_increasing_and_evenly_stepped():
    ds = coupon_dates(mk(date(2035, 3, 15), freq=4))
    assert all(b > a for a, b in zip(ds, ds[1:]))
    assert len(ds) == len({(d.year, d.month) for d in ds})


def test_business_day_conventions():
    sat = date(2026, 8, 29)   # Saturday, month-end weekend
    assert adjust(sat, BusinessDay.FOLLOWING) == date(2026, 8, 31)
    assert adjust(sat, BusinessDay.PRECEDING) == date(2026, 8, 28)
    sat2 = date(2026, 10, 31)  # Saturday; following would roll to November
    assert adjust(sat2, BusinessDay.FOLLOWING) == date(2026, 11, 2)
    assert adjust(sat2, BusinessDay.MODIFIED_FOLLOWING) == date(2026, 10, 30)
    assert adjust(sat, BusinessDay.NONE) == sat


def test_holidays_are_respected():
    mon = date(2026, 8, 31)
    assert adjust(date(2026, 8, 29), BusinessDay.FOLLOWING, holidays={mon}) == date(2026, 9, 1)


def test_period_info_settlement_on_coupon_date_uses_new_period():
    b = mk(date(2030, 6, 15), date(2020, 6, 15))
    prev, nxt, rem = period_info(b, date(2026, 6, 15))
    assert prev == date(2026, 6, 15) and nxt == date(2026, 12, 15)
    assert rem[0] == nxt and rem[-1] == b.maturity_date


def test_matured_and_pre_issue_settlement_rejected():
    b = mk(date(2030, 6, 15))
    with pytest.raises(MaturedBondError):
        period_info(b, date(2030, 6, 15))
    with pytest.raises(InvalidTermSheetError):
        period_info(b, date(2019, 1, 1))


@pytest.mark.parametrize("kw", [
    dict(frequency=5), dict(coupon_rate=-0.01), dict(coupon_rate=1.5),
    dict(redemption=0), dict(face=-1)])
def test_term_sheet_validation(kw):
    base = dict(bond_id="v", coupon_rate=D("0.05"), frequency=2,
                issue_date=date(2020, 1, 1), maturity_date=date(2030, 1, 1))
    base.update(kw)
    with pytest.raises(InvalidTermSheetError):
        Bond(**base)


def test_maturity_before_issue_rejected():
    with pytest.raises(InvalidTermSheetError):
        mk(date(2019, 1, 1))
