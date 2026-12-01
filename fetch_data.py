"""Download PriceCatcher files from data.gov.my (open data, CC BY 4.0).

Usage:
    python fetch_data.py                 # last 3 months (incl. current)
    python fetch_data.py 2026-10 2026-11 # specific months

Files already downloaded are skipped, except the current month,
which is updated daily and is always downloaded again.
"""
import sys
import time
from datetime import date
from pathlib import Path

import requests

BASE = "https://storage.data.gov.my/pricecatcher"
RAW = Path(__file__).parent / "data" / "raw"
HEADERS = {"User-Agent": "kl-price-tracker (portfolio demo; open-data download)"}


def last_months(n: int) -> list[str]:
    y, m = date.today().year, date.today().month
    out = []
    for _ in range(n):
        out.append(f"{y}-{m:02d}")
        y, m = (y, m - 1) if m > 1 else (y - 1, 12)
    return sorted(out)


def download(name: str, force: bool = False) -> None:
    target = RAW / name
    if target.exists() and not force:
        print(f"skip  {name} (already downloaded)")
        return
    r = requests.get(f"{BASE}/{name}", headers=HEADERS, timeout=120)
    if r.status_code == 404:
        print(f"miss  {name} (not published)")
        return
    r.raise_for_status()
    target.write_bytes(r.content)
    print(f"saved {name} ({len(r.content) / 1024:,.0f} KB)")
    time.sleep(1)  # be polite to the server


def main() -> None:
    RAW.mkdir(parents=True, exist_ok=True)
    months = sys.argv[1:] or last_months(3)
    current = f"{date.today():%Y-%m}"
    for f in ("lookup_item.parquet", "lookup_premise.parquet"):
        download(f)
    for m in months:
        download(f"pricecatcher_{m}.parquet", force=(m == current))


if __name__ == "__main__":
    main()
