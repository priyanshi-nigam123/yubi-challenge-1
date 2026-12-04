# Problem 1 – High-Precision Bond Pricing Engine
**Candidate Name:** Priyanshi Nigam
**Institution & Roll Identifier:** [Vellore Institute of Technology, Bhopal | 23BAI10908]
**GitHub Repository Link:** https://github.com/priyanshi-nigam123/yubi-challenge-1
**Target Commit Hash:** 5c1ee3db5a5a5bab5d77466d0978a042a73dd907

## 1. Problem Definition
Price fixed-rate bonds deterministically and fast from term sheets: day-count fractions, cash-flow schedules, accrued interest, price/yield conversion and risk, at 100k-bond scale. "Price elasticity of demand" is interpreted as (a) price sensitivity to yield (duration, convexity, DV01) and (b) an estimated demand curve that maps a price move to order-book demand.

## 2. Solution Approach with use case
1. User supplies term sheet (coupon, frequency, issue/maturity, day count, business-day rule) plus settlement date.
2. Engine validates it, rolls the schedule back from maturity, finds the current coupon period.
3. Given a yield it returns clean/dirty/accrued price; given a price it solves the yield; it also returns duration, convexity, DV01 and the cash-flow table (`python -m bondengine.cli`).
4. Batches of 100k bonds reprice through a NumPy path whenever market yields tick.

*Trade-offs:* two engines. Decimal (50 digits) is the auditable reference; NumPy float64 is the throughput path. Parity is tested rather than assumed. Both share one date/accrual layer, so schedule logic cannot diverge.

## 3. User Interface Design
CLI with price-or-yield input, a risk summary and a cash-flow table; errors print one line, no traceback. `python -m bondengine.run` is the batch/demo entry point writing `results/summary.json` and `prices.csv`.

## 4. System Architecture & Technical Approach
Dirty price = Σ CFₖ/(1+y/f)^(w+k−1), where w = 1 − A/E is the fraction of the current coupon period remaining, clean = dirty − accrued, and the last coupon period uses simple interest. Yield solver: Newton with analytic slope, safeguarded by a maintained bisection bracket, so convergence is guaranteed once the price is bracketed. Risk is analytic (closed-form derivatives), verified against finite differences.
Static work (dates, cash flows, accrual) is precomputed once into padded arrays (`prepare_batch`); the hot path is pure array math with no Python loop over bonds. Curve pricing uses linearly interpolated zero rates and a bisection z-spread. Demand uses log-log OLS (constant elasticity) and linear OLS, with revenue-maximising price where it exists.

## 5. Invariants, Concurrency & Edge Conditions
Invariants (tests, incl. 2000-example stress profile): price(yield(price)) = price (Decimal error < 1e-12); price strictly decreasing in yield; dirty = clean + accrued; 0 ≤ w ≤ 1; par bond prices at 100 on a coupon date; identical inputs give bit-identical outputs; Decimal and NumPy agree to 1e-12 relative; analytic DV01/convexity match finite differences.
Edge cases: leap years, month-end and Feb-end rolls, weekend/holiday adjustment, settlement on a coupon date, last coupon period, zero-coupon, negative yields, matured/pre-issue settlement, unreachable prices (SolverError), invalid term sheets. Validation against Microsoft's documented PRICE (94.63436162) and YIELD examples. Engine is stateless and pure, hence thread-safe.

## 6. Empirical Benchmarks & Performance Metrics
Environment: Windows laptop (12 threads), Docker `python:3.12.10-slim-bookworm`, NumPy 2.1.3; 2,000-bond sample plus 50,000 seeded synthetic bonds (mixed frequencies, 5 day counts, maturities ≤30y).
- Decimal latency per bond: p50 179 µs, p95 854 µs, p99 1262 µs.
- NumPy reprice of 50,000 bonds: 180 ms best = 277k bonds/s, 48× Decimal p50; one-off prepare 8.6 s.
- Batch yield solve (50k): 6.7 s, all converged.
- Parity max relative error 3.1e-14; yield round trip 1.1e-13 (NumPy), 7e-40 (Decimal).
- 54 tests pass in ~3 s.
Whole one-command run takes ~30 s.

## 7. Trade-Off Analysis & Scalability Limits
Float64 gives speed at ~1e-14 relative error versus exact Decimal. Padding to the longest schedule wastes memory but keeps the kernel branch-free. Regular coupons only: no odd stubs, calls or floaters.
At 10× (500k bonds): padded cash-flow arrays reach ≈2.9 GB (500k×360×8 B×2) and prepare takes ≈85 s (Python date loop). Remediation: bucket bonds by cash-flow count (or CSR layout), cache schedules per (maturity, frequency, convention), shard across processes, and reprice only bonds whose yield changed.

## 8. AI Assistance Audit Log
Tool: Claude (Anthropic) for code generation; all tests were run locally (Windows) and in Docker.
**Flaw 1 (design):** Claude used a 360/f coupon period for ACT/360 and ACT/365F. Hypothesis stress found a zero-coupon bond a week before maturity where w went negative and price rose with yield. Diagnosis: actual periods (365 days) exceed the nominal 360. Fix: discount fraction uses actual period days, accrual keeps the convention basis, plus a regression test.
**Flaw 2 (tests):** Claude asserted exact `clean + accrued == dirty`; it failed by one ulp from rounding. Fix: 1e-45 tolerance.
**Flaw 3 (solver):** Claude's safeguarded Newton returned `err == 0` at an exact root (par zero-coupon, y = 0), fell outside the bracket and bisected away without settling. Stress profile caught it after the default run passed. Fix: return immediately when `err == 0`; regression test added.
