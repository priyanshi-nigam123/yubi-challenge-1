"""Day-count conventions. All results are exact Decimals."""
from __future__ import annotations

import calendar
from datetime import date
from decimal import Decimal
from enum import Enum


class DayCount(str, Enum):
    THIRTY_360_US = "30/360"      # US (NASD) bond basis
    THIRTY_E_360 = "30E/360"      # Eurobond basis
    ACT_360 = "ACT/360"
    ACT_365F = "ACT/365F"
    ACT_ACT_ISDA = "ACT/ACT-ISDA"
    ACT_ACT_ICMA = "ACT/ACT-ICMA"


_THIRTY = (DayCount.THIRTY_360_US, DayCount.THIRTY_E_360)


def is_leap(year: int) -> bool:
    return calendar.isleap(year)


def last_day_of_month(d: date) -> bool:
    return d.day == calendar.monthrange(d.year, d.month)[1]


def _is_last_feb(d: date) -> bool:
    return d.month == 2 and last_day_of_month(d)


def days_30_360_us(d1: date, d2: date) -> int:
    a, b = d1.day, d2.day
    if _is_last_feb(d1) and _is_last_feb(d2):
        b = 30
    if _is_last_feb(d1):
        a = 30
    if b == 31 and a >= 30:
        b = 30
    if a == 31:
        a = 30
    return 360 * (d2.year - d1.year) + 30 * (d2.month - d1.month) + (b - a)


def days_30e_360(d1: date, d2: date) -> int:
    a, b = min(d1.day, 30), min(d2.day, 30)
    return 360 * (d2.year - d1.year) + 30 * (d2.month - d1.month) + (b - a)


def day_count_days(d1: date, d2: date, dc: DayCount) -> int:
    """Number of days between d1 and d2 as counted by the convention."""
    if dc is DayCount.THIRTY_360_US:
        return days_30_360_us(d1, d2)
    if dc is DayCount.THIRTY_E_360:
        return days_30e_360(d1, d2)
    return (d2 - d1).days


def coupon_period_days(prev: date, nxt: date, dc: DayCount, freq: int) -> Decimal:
    """'E': length of a coupon period expressed in the convention's day units."""
    if dc in _THIRTY or dc is DayCount.ACT_360:
        return Decimal(360) / freq
    if dc is DayCount.ACT_365F:
        return Decimal(365) / freq
    return Decimal((nxt - prev).days)  # ACT/ACT family


def year_fraction(d1: date, d2: date, dc: DayCount) -> Decimal:
    """Generic year fraction (used by curve pricing). ICMA needs a period: use accrual helpers."""
    if d2 < d1:
        return -year_fraction(d2, d1, dc)
    if dc in _THIRTY:
        return Decimal(day_count_days(d1, d2, dc)) / Decimal(360)
    if dc is DayCount.ACT_360:
        return Decimal((d2 - d1).days) / Decimal(360)
    if dc is DayCount.ACT_365F:
        return Decimal((d2 - d1).days) / Decimal(365)
    if dc is DayCount.ACT_ACT_ISDA:
        if d1.year == d2.year:
            return Decimal((d2 - d1).days) / Decimal(366 if is_leap(d1.year) else 365)
        first = (date(d1.year + 1, 1, 1) - d1).days
        last = (d2 - date(d2.year, 1, 1)).days
        whole = d2.year - d1.year - 1
        return (Decimal(first) / Decimal(366 if is_leap(d1.year) else 365)
                + Decimal(whole)
                + Decimal(last) / Decimal(366 if is_leap(d2.year) else 365))
    raise ValueError("ACT/ACT-ICMA year fraction requires a coupon period; use accrual helpers")
