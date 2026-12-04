"""Command-line pricer:  python -m bondengine.cli --coupon 5.75 --issue 2007-11-15 --maturity 2017-11-15 \
                              --settlement 2008-02-15 --yield 6.5
Give --yield (percent) to get a price, or --price (clean, per 100) to solve the yield."""
from __future__ import annotations

import argparse
import sys
from datetime import date
from decimal import Decimal

from .daycount import DayCount
from .errors import BondEngineError
from .pricing import cash_flow_table, price_from_yield, solve_ytm
from .risk import risk_measures
from .termsheet import Bond, BusinessDay


def _pct(s: str) -> Decimal:
    return Decimal(s) / 100


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="bondengine.cli", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--coupon", required=True, help="annual coupon, percent (5.75)")
    ap.add_argument("--freq", type=int, default=2, help="coupons per year (default 2)")
    ap.add_argument("--issue", required=True, help="YYYY-MM-DD")
    ap.add_argument("--maturity", required=True, help="YYYY-MM-DD")
    ap.add_argument("--settlement", required=True, help="YYYY-MM-DD")
    ap.add_argument("--daycount", default="30/360", choices=[d.value for d in DayCount])
    ap.add_argument("--bdc", default="modified_following", choices=[b.value for b in BusinessDay])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--yield", dest="ytm", help="yield, percent")
    g.add_argument("--price", help="clean price per 100")
    a = ap.parse_args(argv)
    try:
        bond = Bond("CLI", _pct(a.coupon), a.freq, date.fromisoformat(a.issue),
                    date.fromisoformat(a.maturity), a.daycount, a.bdc)
        settle = date.fromisoformat(a.settlement)
        ytm = _pct(a.ytm) if a.ytm is not None else solve_ytm(bond, settle, Decimal(a.price)).ytm
        r = price_from_yield(bond, settle, ytm)
        m = risk_measures(bond, settle, ytm)
        flows = cash_flow_table(bond, settle)
    except (BondEngineError, ValueError, ArithmeticError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    q = lambda x, n=6: f"{x:.{n}f}"
    print(f"Yield (ytm)        : {q(ytm * 100)} %")
    print(f"Clean price        : {q(r.clean)}")
    print(f"Accrued interest   : {q(r.accrued)}")
    print(f"Dirty price        : {q(r.dirty)}")
    print(f"Macaulay duration  : {q(m.macaulay, 4)} yrs   Modified: {q(m.modified, 4)}")
    print(f"Convexity          : {q(m.convexity, 4)}   DV01 (per 100): {q(m.dv01, 6)}")
    print(f"\n{'accrual date':<13}{'payment date':<13}{'amount':>10}{'periods':>10}")
    for c in flows:
        print(f"{c.pay_date!s:<13}{c.payment_date!s:<13}{q(c.amount, 4):>10}{q(c.periods, 4):>10}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
