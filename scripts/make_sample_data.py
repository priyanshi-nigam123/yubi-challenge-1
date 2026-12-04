"""Regenerate data/sample_bonds.csv deterministically:  python scripts/make_sample_data.py"""
import csv
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from bondengine.synth import generate_bonds  # noqa: E402

bonds, ys = generate_bonds(2000, seed=2026, settlement=date(2026, 12, 4))
out = Path(__file__).resolve().parents[1] / "data" / "sample_bonds.csv"
with out.open("w", newline="") as fh:
    w = csv.writer(fh)
    w.writerow(["bond_id", "coupon_rate", "frequency", "issue_date", "maturity_date",
                "day_count", "business_day", "end_of_month", "market_yield"])
    for b, y in zip(bonds, ys):
        w.writerow([b.bond_id, b.coupon_rate, b.frequency, b.issue_date, b.maturity_date,
                    b.day_count.value, b.business_day.value, int(b.end_of_month), y])
print("wrote", out)
