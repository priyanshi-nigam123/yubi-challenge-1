"""Interest-rate risk analytics (Decimal reference implementation)."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, localcontext

from .pricing import CTX, ONE, accrual_context, _dirty_and_slope, _flows
from .termsheet import Bond


@dataclass(frozen=True)
class RiskMeasures:
    dirty: Decimal
    macaulay: Decimal      # years
    modified: Decimal
    convexity: Decimal
    dv01: Decimal          # price change per 1bp, per 100 par


def risk_measures(bond: Bond, settlement: date, ytm) -> RiskMeasures:
    ytm = Decimal(str(ytm)) if not isinstance(ytm, Decimal) else ytm
    ctx = accrual_context(bond, settlement)
    n, f, w = len(ctx.remaining), bond.frequency, ctx.w
    with localcontext(CTX):
        dirty = _dirty_and_slope(bond, n, w, ytm)[0]
        if n == 1:
            a = w / f
            denom = ONE + a * ytm
            macaulay = a
            modified = a / denom
            convexity = 2 * a * a / (denom * denom)
        else:
            base = ONE + ytm / f
            v = ONE / base
            d = base ** (-w)
            t = w
            s_t = s_cv = Decimal(0)
            for cf in _flows(bond, n):
                s_t += t * cf * d
                s_cv += cf * t * (t + 1) * d * v * v
                d *= v
                t += ONE
            macaulay = s_t / dirty / f
            modified = macaulay / base
            convexity = s_cv / dirty / (f * f)
        dv01 = modified * dirty / 10000
    return RiskMeasures(dirty, macaulay, modified, convexity, dv01)
