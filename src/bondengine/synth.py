"""Deterministic synthetic bond universe (seeded Mersenne Twister -> identical on every platform)."""
from __future__ import annotations

import random
from datetime import date, timedelta
from decimal import Decimal
from typing import List, Tuple

from .daycount import DayCount
from .termsheet import Bond, BusinessDay

_FREQS = (1, 2, 2, 2, 4, 12)
_DCS = (DayCount.THIRTY_360_US, DayCount.THIRTY_E_360, DayCount.ACT_360,
        DayCount.ACT_365F, DayCount.ACT_ACT_ICMA)
_BDCS = (BusinessDay.MODIFIED_FOLLOWING, BusinessDay.FOLLOWING, BusinessDay.NONE)


def generate_bonds(n: int, seed: int, settlement: date) -> Tuple[List[Bond], List[Decimal]]:
    rng = random.Random(seed)
    bonds, yields = [], []
    for i in range(n):
        issue = settlement - timedelta(days=rng.randint(0, 3650))
        maturity = settlement + timedelta(days=rng.randint(1, 365 * 30))
        coupon = Decimal(0) if rng.random() < 0.05 else Decimal(rng.randint(1, 48)) / Decimal(400)
        bonds.append(Bond(f"SYN{i:06d}", coupon, rng.choice(_FREQS), issue, maturity,
                          rng.choice(_DCS), rng.choice(_BDCS), rng.random() < 0.5))
        y = max(-0.01, float(coupon) + rng.gauss(0.005, 0.01))
        yields.append(Decimal(str(round(y, 6))))
    return bonds, yields
