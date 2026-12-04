"""Price elasticity of demand for bonds (primary/secondary order books).

Two demand models, both estimated from observed (price, quantity) pairs:
  * constant elasticity:  Q = Q0 * (P/P0)^(-e)       (log-log OLS)
  * linear:               Q = a - b*P                (OLS), point elasticity e(P) = b*P/Q
and a bridge from yield shocks to demand via bond price change.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional, Sequence


def _ols(x: Sequence[float], y: Sequence[float]):
    n = len(x)
    if n < 2 or n != len(y):
        raise ValueError("need >= 2 paired observations")
    mx, my = sum(x) / n, sum(y) / n
    sxx = sum((a - mx) ** 2 for a in x)
    if sxx == 0:
        raise ValueError("prices have zero variance")
    slope = sum((a - mx) * (b - my) for a, b in zip(x, y)) / sxx
    intercept = my - slope * mx
    ss_tot = sum((b - my) ** 2 for b in y)
    ss_res = sum((b - (intercept + slope * a)) ** 2 for a, b in zip(x, y))
    r2 = 1.0 if ss_tot == 0 else 1 - ss_res / ss_tot
    return slope, intercept, r2


@dataclass(frozen=True)
class ConstantElasticity:
    elasticity: float     # e > 0 means demand falls as price rises
    q_ref: float
    p_ref: float
    r2: float

    def demand(self, price: float) -> float:
        return self.q_ref * (price / self.p_ref) ** (-self.elasticity)

    def classify(self) -> str:
        return "elastic" if self.elasticity > 1 else "inelastic" if self.elasticity < 1 else "unit-elastic"

    def revenue_maximising_price(self) -> Optional[float]:
        """Revenue P*Q is monotone for constant elasticity, so there is no interior optimum."""
        return None


def fit_constant_elasticity(prices: Sequence[float], quantities: Sequence[float]) -> ConstantElasticity:
    if min(prices) <= 0 or min(quantities) <= 0:
        raise ValueError("prices and quantities must be positive")
    lp, lq = [math.log(p) for p in prices], [math.log(q) for q in quantities]
    slope, intercept, r2 = _ols(lp, lq)
    p_ref = math.exp(sum(lp) / len(lp))
    q_ref = math.exp(intercept + slope * math.log(p_ref))
    return ConstantElasticity(-slope, q_ref, p_ref, r2)


@dataclass(frozen=True)
class LinearDemand:
    a: float
    b: float
    r2: float

    def demand(self, price: float) -> float:
        return max(0.0, self.a - self.b * price)

    def elasticity_at(self, price: float) -> float:
        q = self.demand(price)
        return math.inf if q == 0 else self.b * price / q

    def revenue_maximising_price(self) -> float:
        return self.a / (2 * self.b)      # where |elasticity| = 1


def fit_linear_demand(prices: Sequence[float], quantities: Sequence[float]) -> LinearDemand:
    slope, intercept, r2 = _ols(prices, quantities)
    if slope >= 0:
        raise ValueError("fitted demand curve is not downward sloping")
    return LinearDemand(intercept, -slope, r2)


def demand_after_price_change(q0: float, p0: float, p1: float, elasticity: float) -> float:
    """Constant-elasticity response of quantity to a price move p0 -> p1."""
    return q0 * (p1 / p0) ** (-elasticity)
