"""Exact numerical parity: NumPy float64 hot path vs Decimal reference."""
from datetime import date
from decimal import Decimal as D

import numpy as np
import pytest

from bondengine import vectorized as vz
from bondengine.pricing import price_from_yield, solve_ytm
from bondengine.risk import risk_measures
from bondengine.synth import generate_bonds

SETTLE = date(2026, 12, 4)


@pytest.fixture(scope="module")
def universe():
    bonds, ys = generate_bonds(400, seed=7, settlement=SETTLE)
    return bonds, ys, vz.prepare_batch(bonds, SETTLE), np.array([float(y) for y in ys])


def test_price_parity_relative_1e_12(universe):
    bonds, ys, batch, y = universe
    ref = np.array([float(price_from_yield(b, SETTLE, v).clean) for b, v in zip(bonds, ys)])
    got = vz.clean_price(batch, y)
    assert np.max(np.abs(got - ref) / ref) < 1e-12


def test_ytm_parity_and_convergence(universe):
    bonds, ys, batch, y = universe
    clean = vz.clean_price(batch, y)
    sol, ok = vz.solve_ytm(batch, clean)
    assert ok.all()
    assert np.max(np.abs(sol - y)) < 1e-9
    ref = float(solve_ytm(bonds[0], SETTLE, D(float(clean[0]))).ytm)
    assert abs(sol[0] - ref) < 1e-9


def test_risk_parity(universe):
    bonds, ys, batch, y = universe
    r = vz.risk(batch, y)
    for i in range(0, len(bonds), 7):
        m = risk_measures(bonds[i], SETTLE, ys[i])
        for key in ("macaulay", "modified", "convexity", "dv01"):
            assert abs(r[key][i] - float(getattr(m, key))) <= 1e-9 * max(1.0, abs(float(getattr(m, key))))


def test_batch_is_bit_for_bit_deterministic(universe):
    _, _, batch, y = universe
    a, b = vz.clean_price(batch, y), vz.clean_price(batch, y)
    assert a.tobytes() == b.tobytes()
    b1, _ = generate_bonds(50, 3, SETTLE)
    b2, _ = generate_bonds(50, 3, SETTLE)
    assert b1 == b2


def test_batch_price_monotone_in_yield(universe):
    _, _, batch, y = universe
    assert np.all(vz.clean_price(batch, y + 0.001) < vz.clean_price(batch, y))


def test_batch_handles_last_coupon_and_mixed_lengths():
    from bondengine.termsheet import Bond
    bonds = [Bond("a", D("0.05"), 2, date(2020, 1, 15), date(2027, 1, 15)),
             Bond("b", D("0.05"), 2, date(2020, 1, 15), date(2026, 12, 20)),   # single coupon left
             Bond("c", D(0), 1, date(2020, 1, 1), date(2056, 1, 1))]           # long zero
    batch = vz.prepare_batch(bonds, SETTLE)
    y = np.array([0.04, 0.04, 0.04])
    for i, b in enumerate(bonds):
        assert abs(vz.clean_price(batch, y)[i] - float(price_from_yield(b, SETTLE, D("0.04")).clean)) < 1e-10
