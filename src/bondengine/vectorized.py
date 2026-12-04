"""High-throughput NumPy engine (float64). Split into:
   prepare_batch(): per-term-sheet static precompute (dates, cash flows, accrued) -- done once
   price/ytm/risk: pure array math -- the hot path when market yields tick.
Date logic is shared with the Decimal reference (accrual_context), so parity is by construction.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Sequence, Tuple

import numpy as np

from .pricing import accrual_context
from .termsheet import Bond


@dataclass(frozen=True)
class BondBatch:
    cf: np.ndarray        # (N, M) cash flows, zero padded
    t: np.ndarray         # (N, M) discount exponents in periods, zero padded
    freq: np.ndarray      # (N,)
    accrued: np.ndarray   # (N,)
    single: np.ndarray    # (N,) bool: only one coupon left -> simple interest
    coupon: np.ndarray    # (N,) annual coupon rate (initial yield guess)

    def __len__(self) -> int:
        return self.cf.shape[0]


def prepare_batch(bonds: Sequence[Bond], settlement: date) -> BondBatch:
    ctxs = [accrual_context(b, settlement) for b in bonds]
    n = len(bonds)
    m = max(len(c.remaining) for c in ctxs)
    cf = np.zeros((n, m))
    t = np.zeros((n, m))
    freq = np.empty(n)
    accrued = np.empty(n)
    single = np.zeros(n, dtype=bool)
    coupon = np.empty(n)
    steps = np.arange(m, dtype=float)
    for i, (b, c) in enumerate(zip(bonds, ctxs)):
        k = len(c.remaining)
        cpn = float(b.coupon_per_period)
        cf[i, :k] = cpn
        cf[i, k - 1] = cpn + float(b.redemption)
        t[i, :k] = float(c.w) + steps[:k]
        freq[i], accrued[i], single[i], coupon[i] = b.frequency, float(c.accrued), k == 1, float(b.coupon_rate)
    return BondBatch(cf, t, freq, accrued, single, coupon)


def dirty_price(batch: BondBatch, y: np.ndarray) -> np.ndarray:
    base = 1.0 + y / batch.freq
    disc = np.power(base[:, None], -batch.t)
    dirty = (batch.cf * disc).sum(axis=1)
    simple = batch.cf[:, 0] / (1.0 + batch.t[:, 0] * y / batch.freq)
    return np.where(batch.single, simple, dirty)


def clean_price(batch: BondBatch, y: np.ndarray) -> np.ndarray:
    return dirty_price(batch, y) - batch.accrued


def _dirty_and_slope(batch: BondBatch, y: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    f = batch.freq
    base = 1.0 + y / f
    disc = np.power(base[:, None], -batch.t)
    pv = batch.cf * disc
    price = pv.sum(axis=1)
    slope = -(batch.t * pv).sum(axis=1) / (f * base)
    a = batch.t[:, 0] / f
    den = 1.0 + a * y
    c0 = batch.cf[:, 0]
    price = np.where(batch.single, c0 / den, price)
    slope = np.where(batch.single, -c0 * a / (den * den), slope)
    return price, slope


def solve_ytm(batch: BondBatch, clean: np.ndarray, tol: float = 1e-13,
              max_iter: int = 100) -> Tuple[np.ndarray, np.ndarray]:
    """Vectorised safeguarded Newton. Returns (ytm, converged_mask)."""
    target = clean + batch.accrued
    lo = np.full(len(batch), -0.9) * batch.freq
    hi = np.full(len(batch), 20.0)
    y = np.clip(batch.coupon, lo + 1e-9, hi - 1e-9)
    done = np.zeros(len(batch), dtype=bool)
    for _ in range(max_iter):
        p, dp = _dirty_and_slope(batch, y)
        err = p - target
        lo = np.where(err > 0, y, lo)
        hi = np.where(err <= 0, y, hi)
        with np.errstate(divide="ignore", invalid="ignore"):
            step = y - err / dp
        bad = ~np.isfinite(step) | (step <= lo) | (step >= hi)
        step = np.where(bad, 0.5 * (lo + hi), step)
        newly = ~done & ((np.abs(step - y) < tol) | ((hi - lo) < tol))
        y = np.where(done, y, step)
        done |= newly
        if done.all():
            break
    p, _ = _dirty_and_slope(batch, y)
    converged = np.abs(p - target) < 1e-8 * np.maximum(1.0, np.abs(target))
    return y, converged


def risk(batch: BondBatch, y: np.ndarray) -> dict:
    f = batch.freq
    base = 1.0 + y / f
    disc = np.power(base[:, None], -batch.t)
    pv = batch.cf * disc
    dirty = pv.sum(axis=1)
    mac = (batch.t * pv).sum(axis=1) / dirty / f
    cvx = (batch.cf * batch.t * (batch.t + 1.0) * disc / (base * base)[:, None]).sum(axis=1) / dirty / (f * f)
    mod = mac / base
    a = batch.t[:, 0] / f
    den = 1.0 + a * y
    simple_dirty = batch.cf[:, 0] / den
    mac = np.where(batch.single, a, mac)
    mod = np.where(batch.single, a / den, mod)
    cvx = np.where(batch.single, 2 * a * a / (den * den), cvx)
    dirty = np.where(batch.single, simple_dirty, dirty)
    return {"dirty": dirty, "macaulay": mac, "modified": mod, "convexity": cvx,
            "dv01": mod * dirty / 1e4}
