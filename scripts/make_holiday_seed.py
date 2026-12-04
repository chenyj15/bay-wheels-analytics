"""Regenerate dbt/seeds/us_federal_holidays.csv (observed dates) with the `holidays` package.

python scripts/make_holiday_seed.py 2018 2028
"""

import csv
import sys
from pathlib import Path

import holidays

first, last = (int(a) for a in sys.argv[1:3]) if len(sys.argv) >= 3 else (2018, 2028)
out = Path(__file__).resolve().parents[1] / "dbt" / "seeds" / "us_federal_holidays.csv"
rows = sorted(holidays.US(years=range(first, last + 1), observed=True).items())
with open(out, "w", newline="") as fh:
    writer = csv.writer(fh)
    writer.writerow(["holiday_date", "holiday_name"])
    writer.writerows((d.isoformat(), name) for d, name in rows)
print(f"wrote {len(rows)} rows to {out}")
