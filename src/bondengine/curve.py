"""Zero-rate curve (continuous compounding, linear interpolation) and spread pricing."""
from __future__ import annotations

import math
from bisect import bisect_right
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Sequence

from .daycount import DayCount, year_fraction
from .errors import SolverError
from .pricing import accrual_context, _flows
from .termsheet import Bond


@dataclass(frozen=True)
class ZeroCurve:
    tenors: Sequence[float]      # years, strictly increasing
    rates: Sequence[float]       # continuously-compounded zero rates

    def __post_init__(self):
        if len(self.tenors) != len(self.rates) or len(self.tenors) == 0:
            raise ValueError("tenors and rates must be same non-zero length")
        if any(b <= a for a, b in zip(self.tenors, self.tenors[1:])):
            raise ValueError("tenors must be strictly increasing")

    def zero(self, t: float) -> float:
        ts, rs = self.tenors, self.rates
        if t <= ts[0]:
            return rs[0]
        if t >= ts[-1]:
            return rs[-1]
        i = bisect_right(ts, t)
        w = (t - ts[i - 1]) / (ts[i] - ts[i - 1])
        return rs[i - 1] * (1 - w) + rs[i] * w

    def discount(self, t: float, spread: float = 0.0) -> float:
        return math.exp(-(self.zero(t) + spread) * t)


def dirty_price_on_curve(bond: Bond, settlement: date, curve: ZeroCurve, z_spread: float = 0.0) -> float:
    ctx = accrual_context(bond, settlement)
    total = 0.0
    for d, cf in zip(ctx.remaining, _flows(bond, len(ctx.remaining))):
        t = float(year_fraction(settlement, d, DayCount.ACT_365F))
        total += float(cf) * curve.discount(t, z_spread)
    return total


def solve_z_spread(bond: Bond, settlement: date, curve: ZeroCurve, clean_price: float) -> float:
    ctx = accrual_context(bond, settlement)
    target = clean_price + float(ctx.accrued)
    lo, hi = -0.5, 5.0
    f = lambda s: dirty_price_on_curve(bond, settlement, curve, s) - target
    if f(lo) < 0 or f(hi) > 0:
        raise SolverError("z-spread outside [-50%, 500%]")
    for _ in range(200):
        mid = 0.5 * (lo + hi)
        if f(mid) > 0:
            lo = mid
        else:
            hi = mid
        if hi - lo < 1e-14:
            break
    return 0.5 * (lo + hi)
