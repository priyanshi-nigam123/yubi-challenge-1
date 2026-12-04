"""Reference pricing engine: exact Decimal arithmetic (50 digits), fully deterministic.

Conventions (street / ISMA-style, matches Excel PRICE/YIELD on 30/360 and ACT/ACT):
  w      = 1 - A/E           fraction of the current coupon period still ahead, always in [0, 1]
                             (30/360 & ACT/ACT: convention days; ACT/360 & ACT/365F: actual days)
  dirty  = sum_k CF_k / (1+y/f)^(w+k-1)      (k = 1..N remaining coupons)
  clean  = dirty - accrued,   accrued = coupon * A/E      (ACT/360, ACT/365F: 100 * rate * actual_days / 360|365)
  last coupon period (N=1): simple interest  dirty = (R+C) / (1 + w*y/f)
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Context, Decimal, ROUND_HALF_EVEN, localcontext
from typing import List

from .daycount import DayCount, coupon_period_days, day_count_days
from .errors import SolverError
from .schedule import adjust, period_info
from .termsheet import Bond

CTX = Context(prec=50, rounding=ROUND_HALF_EVEN)
ONE = Decimal(1)


@dataclass(frozen=True)
class Accrual:
    prev: date
    nxt: date
    remaining: List[date]
    A: Decimal          # accrued days (convention units)
    E: Decimal          # coupon period length (convention units)
    w: Decimal          # fraction of period remaining
    accrued: Decimal    # accrued interest per 100


@dataclass(frozen=True)
class PriceResult:
    clean: Decimal
    dirty: Decimal
    accrued: Decimal
    ytm: Decimal


@dataclass(frozen=True)
class YieldResult:
    ytm: Decimal
    iterations: int


@dataclass(frozen=True)
class CashFlow:
    pay_date: date              # unadjusted (accrual) date
    payment_date: date          # business-day adjusted
    amount: Decimal             # per 100 par
    periods: Decimal            # discounting exponent from settlement


def accrual_context(bond: Bond, settlement: date) -> Accrual:
    prev, nxt, remaining = period_info(bond, settlement)
    dc = bond.day_count
    with localcontext(CTX):
        if dc in (DayCount.ACT_360, DayCount.ACT_365F):
            # Accrual uses the convention's basis; discounting fraction uses the *actual* period
            # so that 0 <= w <= 1 always (a 360-day "period" would make w negative in long periods).
            A = Decimal((settlement - prev).days)
            E = Decimal((nxt - prev).days)
            basis = Decimal(360 if dc is DayCount.ACT_360 else 365)
            accrued = Decimal(100) * bond.coupon_rate * A / basis
        else:
            A = Decimal(day_count_days(prev, settlement, dc))
            E = coupon_period_days(prev, nxt, dc, bond.frequency)
            accrued = bond.coupon_per_period * A / E
        w = ONE - A / E
    return Accrual(prev, nxt, remaining, A, E, w, accrued)


def _flows(bond: Bond, n: int) -> List[Decimal]:
    c = bond.coupon_per_period
    return [c] * (n - 1) + [c + bond.redemption]


def _dirty_and_slope(bond: Bond, n: int, w: Decimal, y: Decimal):
    """Return (dirty price, dP/dy). Must be called inside localcontext(CTX)."""
    f = bond.frequency
    c, red = bond.coupon_per_period, bond.redemption
    if n == 1:
        a = w / f
        denom = ONE + a * y
        if denom <= 0:
            raise SolverError("yield out of domain")
        p = (c + red) / denom
        return p, -(c + red) * a / (denom * denom)
    base = ONE + y / f
    if base <= 0:
        raise SolverError("yield out of domain (1 + y/f <= 0)")
    v = ONE / base
    d = base ** (-w)
    price = Decimal(0)
    slope_num = Decimal(0)
    t = w
    for cf in _flows(bond, n):
        price += cf * d
        slope_num += t * cf * d
        d *= v
        t += ONE
    return price, -slope_num / (f * base)


def dirty_price(bond: Bond, settlement: date, ytm: Decimal, ctx: Accrual | None = None) -> Decimal:
    ctx = ctx or accrual_context(bond, settlement)
    with localcontext(CTX):
        return _dirty_and_slope(bond, len(ctx.remaining), ctx.w, Decimal(ytm))[0]


def price_from_yield(bond: Bond, settlement: date, ytm) -> PriceResult:
    ytm = Decimal(str(ytm)) if not isinstance(ytm, Decimal) else ytm
    ctx = accrual_context(bond, settlement)
    dirty = dirty_price(bond, settlement, ytm, ctx)
    with localcontext(CTX):
        return PriceResult(dirty - ctx.accrued, dirty, ctx.accrued, ytm)


def solve_ytm(bond: Bond, settlement: date, clean_price, tol: Decimal = Decimal("1e-20"),
              max_iter: int = 200) -> YieldResult:
    """Safeguarded Newton: analytic slope, bisection fallback inside a maintained bracket."""
    clean_price = Decimal(str(clean_price)) if not isinstance(clean_price, Decimal) else clean_price
    ctx = accrual_context(bond, settlement)
    n, f = len(ctx.remaining), bond.frequency
    with localcontext(CTX):
        target = clean_price + ctx.accrued
        if target <= 0:
            raise SolverError("non-positive dirty price")
        lo = Decimal("-0.9") * f if n > 1 else Decimal("-0.9") * f / max(ctx.w, Decimal("0.01"))
        hi = Decimal(10)
        while _dirty_and_slope(bond, n, ctx.w, hi)[0] > target:
            hi *= 2
            if hi > 10000:
                raise SolverError("price too low to bracket a yield")
        if _dirty_and_slope(bond, n, ctx.w, lo)[0] < target:
            raise SolverError("price too high: implied yield below lower bound")
        y = min(max(bond.coupon_rate, lo + tol), hi - tol)
        for i in range(1, max_iter + 1):
            p, dp = _dirty_and_slope(bond, n, ctx.w, y)
            err = p - target
            if err == 0:                      # exact root (e.g. par zero-yield): stop, don't bisect away
                return YieldResult(y, i)
            if err > 0:
                lo = y
            else:
                hi = y
            step = y - err / dp if dp != 0 else (lo + hi) / 2
            if not (lo < step < hi):
                step = (lo + hi) / 2
            if abs(step - y) < tol or hi - lo < tol:
                return YieldResult(step, i)
            y = step
    raise SolverError(f"no convergence in {max_iter} iterations")


def cash_flow_table(bond: Bond, settlement: date, holidays=()) -> List[CashFlow]:
    ctx = accrual_context(bond, settlement)
    n = len(ctx.remaining)
    flows = _flows(bond, n)
    out = []
    for i, (d, amt) in enumerate(zip(ctx.remaining, flows)):
        out.append(CashFlow(d, adjust(d, bond.business_day, holidays), amt, ctx.w + i))
    return out
