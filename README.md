# Yubi Challenge — Problem 1: High-Precision Bond Pricing Engine

Deterministic, high-throughput fixed-rate bond pricing: term-sheet validation, day-count conventions,
coupon schedules with business-day adjustment, price <-> yield, risk (Macaulay/modified duration,
convexity, DV01), curve / z-spread pricing and price-elasticity-of-demand modelling.

Two engines share one date/accrual layer:

| Engine | Arithmetic | Role |
|---|---|---|
| `pricing.py`, `risk.py` | `Decimal`, 50 digits | exact **reference**, auditable, deterministic |
| `vectorized.py` | NumPy float64 | **hot path**, 100k+ bonds, parity-tested against reference |

## Run (one command, ~30 s)

```bash
docker build -t yubi-bond-engine . && docker run --rm yubi-bond-engine     # or:  make docker
```
Without Docker (Python 3.12):
```bash
pip install -r requirements.txt
make run                       # Linux/macOS
# Windows PowerShell:  $env:PYTHONPATH="src"; python -m bondengine.run
```
Price one bond: `python -m bondengine.cli --coupon 5.75 --issue 2007-11-15 --maturity 2017-11-15 --settlement 2008-02-15 --yield 6.5` (set `PYTHONPATH=src`).
Tests: `make test` (or `python -m pytest`) — 53 tests incl. property-based invariants.
Stress: `make stress` (2000 random examples per property).
Outputs: `results/summary.json`, `results/prices.csv`.

## Execution flow
```
data/sample_bonds.csv -> Bond (validated, immutable)
   -> schedule.coupon_dates (backward from maturity, EOM rule) -> period_info(settlement)
   -> pricing.accrual_context (A, E, w, accrued)                      <- shared by BOTH engines
        |-> Decimal engine: price_from_yield / solve_ytm / risk_measures
        '-> prepare_batch -> NumPy: clean_price / solve_ytm / risk
   -> parity check, yield round-trip, benchmarks, results/
```

## Layout
```
src/bondengine/  daycount, termsheet, schedule, pricing, risk, vectorized, curve, demand, synth, run, cli
tests/           day-count/schedule, pricing & risk invariants (hypothesis), Decimal<->NumPy parity, curve/demand
data/            sample_bonds.csv (2000 synthetic bonds, deterministic; regenerate: scripts/make_sample_data.py)
```

## Conventions (explicit, so results are reproducible)
* Prices quoted per 100 par. `dirty = sum CF_k / (1+y/f)^(w+k-1)`, `clean = dirty - accrued`.
* `w` = fraction of the current coupon period remaining, always in [0,1]. Last coupon period uses simple interest.
* Day counts: 30/360 US, 30E/360, ACT/360, ACT/365F, ACT/ACT ISDA (year fractions) and ICMA (period based).
* Schedules roll backward from maturity; month-end rule optional; accrual uses *unadjusted* dates,
  payment dates are business-day adjusted (following / modified following / preceding, custom holidays).
* Validated against Microsoft's documented `PRICE` (94.63436162) and `YIELD` (6.5%) examples.
* Known limitation: regular coupon schedules only (no odd first/last stub, no calls/floaters).
