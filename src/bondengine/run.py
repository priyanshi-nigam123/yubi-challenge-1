"""End-to-end run on sample data:  python -m bondengine.run
Prices every bond with BOTH engines, proves parity, round-trips yields, computes risk,
benchmarks the hot path and writes results/summary.json + results/prices.csv.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import platform
import random
import time
from datetime import date
from decimal import Decimal
from pathlib import Path

import numpy as np

from . import __version__
from . import vectorized as vz
from .curve import ZeroCurve, dirty_price_on_curve, solve_z_spread
from .demand import demand_after_price_change, fit_constant_elasticity, fit_linear_demand
from .pricing import accrual_context, price_from_yield, solve_ytm
from .risk import risk_measures
from .synth import generate_bonds
from .termsheet import Bond


def load_bonds(path: Path):
    bonds, ys = [], []
    with path.open() as fh:
        for r in csv.DictReader(fh):
            bonds.append(Bond(r["bond_id"], Decimal(r["coupon_rate"]), int(r["frequency"]),
                              date.fromisoformat(r["issue_date"]), date.fromisoformat(r["maturity_date"]),
                              r["day_count"], r["business_day"], bool(int(r["end_of_month"]))))
            ys.append(Decimal(r["market_yield"]))
    return bonds, ys


def pct(a, q):
    return float(np.percentile(a, q))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data", default="data/sample_bonds.csv")
    ap.add_argument("--settlement", default="2026-12-04")
    ap.add_argument("--bench-n", type=int, default=50000)
    ap.add_argument("--out", default="results")
    a = ap.parse_args(argv)
    settle = date.fromisoformat(a.settlement)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    summary = {"engine_version": __version__, "settlement": a.settlement}

    # 1. load + price with the exact reference engine
    bonds, ys = load_bonds(Path(a.data))
    t0 = time.perf_counter()
    ref = [price_from_yield(b, settle, y) for b, y in zip(bonds, ys)]
    t_ref = time.perf_counter() - t0
    print(f"[1] loaded {len(bonds)} bonds; Decimal reference priced all in {t_ref:.2f}s")

    # 2. NumPy engine + exact parity
    batch = vz.prepare_batch(bonds, settle)
    y = np.array([float(v) for v in ys])
    vec = vz.clean_price(batch, y)
    refc = np.array([float(r.clean) for r in ref])
    max_rel = float(np.max(np.abs(vec - refc) / refc))
    print(f"[2] parity Decimal vs NumPy: max relative price error = {max_rel:.2e}")
    assert max_rel < 1e-12, "PARITY BREACH"

    # 3. yield round trip (both engines)
    sol, ok = vz.solve_ytm(batch, vec)
    rt_vec = float(np.max(np.abs(sol - y)))
    rt_dec = max(abs(solve_ytm(b, settle, r.clean).ytm - r.ytm) for b, r in zip(bonds[:300], ref[:300]))
    print(f"[3] yield round trip: NumPy max |dy| = {rt_vec:.2e} (all converged: {bool(ok.all())}); "
          f"Decimal max |dy| = {float(rt_dec):.2e}")
    assert ok.all() and rt_vec < 1e-9

    # 4. risk
    rk = vz.risk(batch, y)
    sample = risk_measures(bonds[0], settle, ys[0])
    print(f"[4] {bonds[0].bond_id}: clean={float(ref[0].clean):.6f} mod.dur={float(sample.modified):.4f} "
          f"convexity={float(sample.convexity):.4f} DV01={float(sample.dv01):.6f}")

    # 5. curve / z-spread demo
    curve = ZeroCurve([0.5, 2, 5, 10, 30], [0.060, 0.063, 0.066, 0.070, 0.072])
    zb = next(b for b in bonds if b.maturity_date.year > 2030)
    zc = float(price_from_yield(zb, settle, Decimal("0.07")).clean)
    zs = solve_z_spread(zb, settle, curve, zc)
    print(f"[5] {zb.bond_id}: z-spread vs sample zero curve = {zs * 1e4:.1f} bp")

    # 6. demand elasticity demo (deterministic synthetic order book for bonds[0])
    rng = random.Random(11)
    p0 = float(ref[0].clean)
    prices = [p0 * (1 + k / 100) for k in range(-5, 6)]
    qty = [1_000_000 * (p / p0) ** -1.8 * (1 + rng.gauss(0, 0.01)) for p in prices]
    ce, lin = fit_constant_elasticity(prices, qty), fit_linear_demand(prices, qty)
    new_clean = float(price_from_yield(bonds[0], settle, ys[0] + Decimal("0.005")).clean)
    q1 = demand_after_price_change(1_000_000, p0, new_clean, ce.elasticity)
    print(f"[6] elasticity e={ce.elasticity:.3f} ({ce.classify()}, R2={ce.r2:.4f}); +50bp yield shock moves "
          f"price {p0:.3f}->{new_clean:.3f}, demand 1,000,000 -> {q1:,.0f}")

    # 7. benchmarks
    lat = []
    for b, v in zip(bonds[:500], ys[:500]):
        s = time.perf_counter_ns()
        price_from_yield(b, settle, v)
        lat.append((time.perf_counter_ns() - s) / 1e3)
    big, bys = generate_bonds(a.bench_n, seed=99, settlement=settle)
    t0 = time.perf_counter()
    bbatch = vz.prepare_batch(big, settle)
    t_prep = time.perf_counter() - t0
    by = np.array([float(v) for v in bys])
    vz.clean_price(bbatch, by)                      # warm-up
    runs = []
    for _ in range(20):
        s = time.perf_counter()
        vz.clean_price(bbatch, by)
        runs.append(time.perf_counter() - s)
    t_ytm0 = time.perf_counter()
    _, ok2 = vz.solve_ytm(bbatch, vz.clean_price(bbatch, by))
    t_ytm = time.perf_counter() - t_ytm0
    best = min(runs)
    bench = {
        "decimal_single_bond_latency_us": {"p50": pct(lat, 50), "p95": pct(lat, 95), "p99": pct(lat, 99)},
        "numpy_batch_size": a.bench_n,
        "numpy_prepare_seconds": t_prep,
        "numpy_reprice_ms": {"p50": pct(runs, 50) * 1e3, "p95": pct(runs, 95) * 1e3, "best": best * 1e3},
        "numpy_throughput_bonds_per_sec": a.bench_n / best,
        "numpy_ytm_solve_seconds": t_ytm, "numpy_ytm_all_converged": bool(ok2.all()),
        "speedup_vs_decimal_p50": (pct(lat, 50) / 1e6) / (pct(runs, 50) / a.bench_n),
    }
    print(f"[7] Decimal latency/bond us p50/p95/p99 = {bench['decimal_single_bond_latency_us']['p50']:.0f}/"
          f"{bench['decimal_single_bond_latency_us']['p95']:.0f}/{bench['decimal_single_bond_latency_us']['p99']:.0f}")
    print(f"    NumPy {a.bench_n} bonds: prepare {t_prep:.2f}s (one-off), rereprice {best * 1e3:.1f} ms "
          f"= {bench['numpy_throughput_bonds_per_sec']:,.0f} bonds/s, "
          f"{bench['speedup_vs_decimal_p50']:.0f}x vs Decimal; batch YTM solve {t_ytm:.2f}s")
    env = {"python": platform.python_version(), "numpy": np.__version__, "os": platform.platform(),
           "machine": platform.machine(), "cpus": os.cpu_count()}
    summary.update(parity_max_rel_error=max_rel, yield_roundtrip_numpy=rt_vec, bench=bench, environment=env,
                   z_spread_bp=zs * 1e4, elasticity=ce.elasticity)
    (out / "summary.json").write_text(json.dumps(summary, indent=2))
    with (out / "prices.csv").open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["bond_id", "yield", "clean", "dirty", "accrued", "modified_duration", "convexity", "dv01"])
        for i, b in enumerate(bonds):
            w.writerow([b.bond_id, float(ys[i]), f"{float(ref[i].clean):.10f}", f"{float(ref[i].dirty):.10f}",
                        f"{float(ref[i].accrued):.10f}", f"{rk['modified'][i]:.8f}",
                        f"{rk['convexity'][i]:.8f}", f"{rk['dv01'][i]:.10f}"])
    print(f"done -> {out}/summary.json, {out}/prices.csv")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
