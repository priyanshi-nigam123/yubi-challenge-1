"""Immutable, validated bond term sheet."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import Enum

from .daycount import DayCount
from .errors import InvalidTermSheetError

VALID_FREQUENCIES = (1, 2, 3, 4, 6, 12)


class BusinessDay(str, Enum):
    NONE = "none"
    FOLLOWING = "following"
    MODIFIED_FOLLOWING = "modified_following"
    PRECEDING = "preceding"


def _dec(x) -> Decimal:
    return x if isinstance(x, Decimal) else Decimal(str(x))


@dataclass(frozen=True)
class Bond:
    """Fixed-rate bullet bond. Prices are quoted per 100 of par; `face` only scales cash amounts."""
    bond_id: str
    coupon_rate: Decimal            # annual, e.g. 0.0575
    frequency: int                  # coupons per year
    issue_date: date
    maturity_date: date
    day_count: DayCount = DayCount.THIRTY_360_US
    business_day: BusinessDay = BusinessDay.MODIFIED_FOLLOWING
    end_of_month: bool = True
    redemption: Decimal = Decimal(100)
    face: Decimal = Decimal(100)

    def __post_init__(self):
        for name in ("coupon_rate", "redemption", "face"):
            object.__setattr__(self, name, _dec(getattr(self, name)))
        object.__setattr__(self, "day_count", DayCount(self.day_count))
        object.__setattr__(self, "business_day", BusinessDay(self.business_day))
        if self.frequency not in VALID_FREQUENCIES:
            raise InvalidTermSheetError(f"frequency must be one of {VALID_FREQUENCIES}")
        if self.coupon_rate < 0 or self.coupon_rate > 1:
            raise InvalidTermSheetError("coupon_rate must be in [0, 1]")
        if self.redemption <= 0 or self.face <= 0:
            raise InvalidTermSheetError("redemption and face must be positive")
        if self.maturity_date <= self.issue_date:
            raise InvalidTermSheetError("maturity_date must be after issue_date")

    @property
    def coupon_per_period(self) -> Decimal:
        return Decimal(100) * self.coupon_rate / self.frequency
