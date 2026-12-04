import os
from datetime import date, timedelta
from decimal import Decimal as D

import pytest
from hypothesis import settings, strategies as st

from bondengine.daycount import DayCount
from bondengine.termsheet import Bond, BusinessDay

settings.register_profile("ci", max_examples=120, deadline=None, derandomize=True)
settings.register_profile("stress", max_examples=2000, deadline=None)
settings.load_profile(os.environ.get("HYPOTHESIS_PROFILE", "ci"))

SETTLE = date(2026, 12, 4)


@st.composite
def bonds_and_settlement(draw):
    """Random valid bond + settlement strictly inside its life."""
    freq = draw(st.sampled_from([1, 2, 4, 12]))
    coupon = D(draw(st.integers(0, 1200))) / D(10000)
    years = draw(st.integers(1, 30))
    issue = date(2000, 1, 1) + timedelta(days=draw(st.integers(0, 9000)))
    try:
        maturity = issue.replace(year=issue.year + years)
    except ValueError:                      # Feb 29
        maturity = issue.replace(year=issue.year + years, day=28)
    dc = draw(st.sampled_from(list(DayCount)))
    bdc = draw(st.sampled_from(list(BusinessDay)))
    eom = draw(st.booleans())
    bond = Bond("H", coupon, freq, issue, maturity, dc, bdc, eom)
    span = (maturity - issue).days
    settle = issue + timedelta(days=draw(st.integers(0, span - 1)))
    return bond, settle


yields = st.integers(-100, 3000).map(lambda bp: D(bp) / D(10000))


@pytest.fixture
def excel_bond():
    """Microsoft documentation example for PRICE: 5.75% semi-annual, 30/360."""
    return Bond("XL", D("0.0575"), 2, date(2007, 11, 15), date(2017, 11, 15), DayCount.THIRTY_360_US)
