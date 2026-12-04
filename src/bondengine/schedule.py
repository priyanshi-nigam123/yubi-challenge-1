"""Coupon schedule generation (backward from maturity) and business-day adjustment."""
from __future__ import annotations

import calendar
from bisect import bisect_right
from datetime import date, timedelta
from typing import Collection, List, Tuple

from .daycount import last_day_of_month
from .errors import InvalidTermSheetError, MaturedBondError
from .termsheet import Bond, BusinessDay


def _shift(anchor: date, months: int, eom: bool) -> date:
    y, m = divmod(anchor.year * 12 + (anchor.month - 1) + months, 12)
    m += 1
    last = calendar.monthrange(y, m)[1]
    if eom and last_day_of_month(anchor):
        return date(y, m, last)
    return date(y, m, min(anchor.day, last))


def coupon_dates(bond: Bond) -> List[date]:
    """Unadjusted ascending dates [d0 <= issue, ..., maturity]. Accrual runs on unadjusted dates."""
    step = 12 // bond.frequency
    dates = [bond.maturity_date]
    k = 0
    while dates[-1] > bond.issue_date:
        k += 1
        dates.append(_shift(bond.maturity_date, -k * step, bond.end_of_month))
    dates.reverse()
    return dates


def is_business_day(d: date, holidays: Collection[date] = ()) -> bool:
    return d.weekday() < 5 and d not in holidays


def adjust(d: date, bdc: BusinessDay, holidays: Collection[date] = ()) -> date:
    if bdc is BusinessDay.NONE or is_business_day(d, holidays):
        return d
    if bdc is BusinessDay.PRECEDING:
        step, out = -1, d
        while not is_business_day(out, holidays):
            out += timedelta(days=1) * step
        return out
    out = d
    while not is_business_day(out, holidays):
        out += timedelta(days=1)
    if bdc is BusinessDay.MODIFIED_FOLLOWING and out.month != d.month:
        out = d
        while not is_business_day(out, holidays):
            out -= timedelta(days=1)
    return out


def period_info(bond: Bond, settlement: date) -> Tuple[date, date, List[date]]:
    """Return (previous coupon, next coupon, remaining coupon dates > settlement)."""
    if settlement >= bond.maturity_date:
        raise MaturedBondError(f"{bond.bond_id}: settlement {settlement} >= maturity {bond.maturity_date}")
    if settlement < bond.issue_date:
        raise InvalidTermSheetError(f"{bond.bond_id}: settlement {settlement} before issue {bond.issue_date}")
    dates = coupon_dates(bond)
    i = bisect_right(dates, settlement)   # dates[i-1] <= settlement < dates[i]
    return dates[i - 1], dates[i], dates[i:]
