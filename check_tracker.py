"""Independent checks for tracker.py.

Recomputes key numbers from the raw files with plain Python (csv-style loops,
statistics.median) instead of pandas groupby, and compares them with the
report. Run after tracker.py:  python check_tracker.py
"""
import statistics
from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal
from datetime import timedelta
from pathlib import Path

import pandas as pd

import tracker as t

ROOT = Path(__file__).parent
OUT = ROOT / "output"
fails: list[str] = []


def r2(x: float, q: str = "0.01") -> float:
    """Half-up rounding, written separately from tracker.py on purpose."""
    return float(Decimal(repr(float(x))).quantize(Decimal(q), rounding=ROUND_HALF_UP))


def check(cond: bool, msg: str) -> None:
    print(("PASS  " if cond else "FAIL  ") + msg)
    if not cond:
        fails.append(msg)


# ---- rebuild the filtered dataset row by row ----
items = {r.item_code: r for r in pd.read_parquet(t.RAW / "lookup_item.parquet").itertuples()
         if r.item_code > 0 and isinstance(r.item, str)}
shops = {}
for r in pd.read_parquet(t.RAW / "lookup_premise.parquet").itertuples():
    ptype = str(r.premise_type).strip()
    if str(r.state).strip() == t.STATE and ptype in t.RETAIL_TYPES:
        shops[r.premise_code] = r

rows = set()
for f in sorted(t.RAW.glob("pricecatcher_*.parquet")):
    for r in pd.read_parquet(f).itertuples(index=False):
        if r.premise_code in shops and r.item_code in items \
                and items[r.item_code].item_group not in t.EXCLUDED_GROUPS:
            rows.add((r.date, r.premise_code, r.item_code, r.price))  # set = drop exact duplicates

by_item = defaultdict(list)
for d, p, i, price in rows:
    by_item[i].append(price)
item_med = {i: statistics.median(v) for i, v in by_item.items()}
clean = [(pd.Timestamp(d), p, i, price) for d, p, i, price in rows
         if price > 0 and t.OUTLIER_LOW <= price / item_med[i] <= t.OUTLIER_HIGH]
n_issues = len(rows) - len(clean)

meta = pd.read_parquet(OUT / "meta.parquet").iloc[0]
check(meta["records"] == len(clean), f"clean records match ({len(clean):,})")
check(meta["issues"] == n_issues, f"set-aside records match ({n_issues:,})")
check(meta["records"] + meta["issues"] == len(rows), "used + set aside = all KL shop records")

# ---- % change for every reported item ----
first = min(r[0] for r in clean)
last = max(r[0] for r in clean)
early_end = first + timedelta(days=t.WINDOW_DAYS - 1)
recent_start = last - timedelta(days=t.WINDOW_DAYS - 1)
early, recent = defaultdict(list), defaultdict(list)
for d, _, i, price in clean:
    if d <= early_end:
        early[i].append(price)
    if d >= recent_start:
        recent[i].append(price)

mv = pd.read_parquet(OUT / "movers.parquet").set_index("item_code")
expected = {i for i in early if len(early[i]) >= t.MIN_OBS and len(recent[i]) >= t.MIN_OBS}
check(set(mv.index) == expected, f"same {len(expected)} items have a % change")
bad = 0
for i in expected:
    e, r = statistics.median(early[i]), statistics.median(recent[i])
    pct = (r - e) / e * 100
    row = mv.loc[i]
    if (row.median_early, row.median_recent, row.change_pct) != (r2(e), r2(r), r2(pct, "0.1")):
        bad += 1
        print(f"      item {i}: report {row.median_early}/{row.median_recent}/{row.change_pct} "
              f"vs check {r2(e)}/{r2(r)}/{r2(pct, '0.1')}")
check(bad == 0, f"medians and % change identical for all {len(expected)} items")

# ---- cheapest shop per basket item really is the lowest price ----
shop_prices = defaultdict(list)
for d, p, i, price in clean:
    if d >= recent_start:
        shop_prices[(i, p)].append(price)
sp = pd.read_parquet(OUT / "store_prices.parquet")
basket = [int(x) for x in meta["basket"].split(",")]
wrong = 0
for i in basket:
    lowest = min(r2(statistics.median(v)) for (ii, _), v in shop_prices.items() if ii == i)
    got = sp[sp.item_code == i]["price"].min()
    if got != lowest:
        wrong += 1
        print(f"      item {i}: report {got} vs check {lowest}")
check(wrong == 0, f"cheapest-shop price correct for all {len(basket)} basket items")

# ---- every report sheet exists and is not empty ----
xl = pd.ExcelFile(OUT / "KL_Price_Report.xlsx")
for s in ["Summary", "Rising Prices", "Falling Prices", "Cheapest Shops", "Weekly Prices", "Data Issues"]:
    filled = s in xl.sheet_names and len(pd.read_excel(xl, sheet_name=s)) > 0
    check(filled, f"sheet '{s}' present and filled")

print()
print("ALL CHECKS PASSED" if not fails else f"{len(fails)} CHECK(S) FAILED")
raise SystemExit(1 if fails else 0)
