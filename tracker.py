"""KL Price Tracker: official PriceCatcher prices for Kuala Lumpur shops.

Reads the raw files in data/raw (see fetch_data.py) and writes:
  output/KL_Price_Report.xlsx   report for a shop owner / buyer
  output/*.parquet               small tables used by the Streamlit app

All numbers are computed here with pandas; nothing is estimated.
"""
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).parent
RAW = ROOT / "data" / "raw"
OUT = ROOT / "output"

STATE = "W.P. Kuala Lumpur"
# Shops only: restaurants and food courts sell cooked food, not groceries.
RETAIL_TYPES = {
    "Pasar Mini", "Pasar Raya / Supermarket", "Kedai Runcit", "Pasar Basah",
    "Hypermarket", "Borong", "Kedai Serbaneka",
}
EXCLUDED_GROUPS = {"MAKANAN SIAP MASAK"}  # cooked food
WINDOW_DAYS = 14          # "recent" and "earliest" comparison windows
MIN_OBS = 30              # min price records per window to report a % change
OUTLIER_LOW, OUTLIER_HIGH = 0.2, 5.0  # vs the item's median price
BASKET_SIZE = 20          # most-reported grocery items
SOURCE = ("Source: PriceCatcher, Ministry of Domestic Trade and Cost of Living (KPDN) "
          "and Department of Statistics Malaysia (DOSM), via data.gov.my. "
          "Licensed under CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/).")


def round_half_up(x: float, places: int = 2) -> float:
    """Round like a shop does: 10.945 -> 10.95 (pandas would give 10.94)."""
    return float(Decimal(repr(float(x))).quantize(Decimal(1).scaleb(-places), ROUND_HALF_UP))


def rhu(s: pd.Series, places: int = 2) -> pd.Series:
    return s.map(lambda v: round_half_up(v, places))


def load() -> tuple[pd.DataFrame, pd.DataFrame]:
    items = pd.read_parquet(RAW / "lookup_item.parquet")
    items = items[items["item_code"] > 0].dropna(subset=["item"])
    prem = pd.read_parquet(RAW / "lookup_premise.parquet")
    for col in ("premise", "premise_type", "state", "district"):
        prem[col] = prem[col].astype("string").str.strip()

    files = sorted(RAW.glob("pricecatcher_*.parquet"))
    if not files:
        raise SystemExit("No price files in data/raw. Run: python fetch_data.py")
    prices = pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)
    prices["date"] = pd.to_datetime(prices["date"])
    prices = prices.drop_duplicates()

    kl = prem[(prem["state"] == STATE) & prem["premise_type"].isin(RETAIL_TYPES)]
    df = (prices.merge(kl, on="premise_code", how="inner")
                .merge(items, on="item_code", how="inner"))
    df = df[~df["item_group"].isin(EXCLUDED_GROUPS)]
    return df.reset_index(drop=True), kl


def split_outliers(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    med = df.groupby("item_code")["price"].transform("median")
    ratio = df["price"] / med
    bad = (df["price"] <= 0) | (ratio < OUTLIER_LOW) | (ratio > OUTLIER_HIGH)
    issues = df[bad].assign(item_median=rhu(med[bad]), ratio=ratio[bad])
    issues["reason"] = issues.apply(
        lambda r: "price is zero or negative" if r.price <= 0
        else (f"below {OUTLIER_LOW:g}x the KL median ({r.ratio:.3f}x)" if r.ratio < OUTLIER_LOW
              else f"above {OUTLIER_HIGH:g}x the KL median ({r.ratio:.2f}x)"), axis=1)
    return df[~bad].copy(), issues


def windows(df: pd.DataFrame) -> tuple[pd.Timestamp, pd.Timestamp, pd.Timestamp, pd.Timestamp]:
    first, last = df["date"].min(), df["date"].max()
    early_end = first + pd.Timedelta(days=WINDOW_DAYS - 1)
    recent_start = last - pd.Timedelta(days=WINDOW_DAYS - 1)
    return first, early_end, recent_start, last


def movers(df: pd.DataFrame) -> pd.DataFrame:
    first, early_end, recent_start, last = windows(df)
    early = df[df["date"] <= early_end].groupby("item_code")["price"].agg(["median", "size"])
    recent = df[df["date"] >= recent_start].groupby("item_code")["price"].agg(["median", "size"])
    m = early.add_suffix("_early").join(recent.add_suffix("_recent"), how="inner")
    m = m[(m["size_early"] >= MIN_OBS) & (m["size_recent"] >= MIN_OBS)]
    m["change_rm"] = m["median_recent"] - m["median_early"]
    m["change_pct"] = m["change_rm"] / m["median_early"] * 100
    info = df.drop_duplicates("item_code").set_index("item_code")[["item", "unit", "item_group"]]
    out = info.join(m, how="inner").reset_index()
    for col, places in (("median_early", 2), ("median_recent", 2), ("change_rm", 2), ("change_pct", 1)):
        out[col] = rhu(out[col], places)
    return out.sort_values("change_pct", ascending=False)


def store_prices(df: pd.DataFrame) -> pd.DataFrame:
    """Median price per item per shop over the recent window."""
    _, _, recent_start, _ = windows(df)
    rec = df[df["date"] >= recent_start]
    sp = (rec.groupby(["item_code", "item", "unit", "premise_code", "premise",
                       "premise_type", "district"], observed=True)["price"]
             .agg(price="median", records="size").reset_index())
    city = rec.groupby("item_code")["price"].median().rename("kl_median")
    sp = sp.merge(city, on="item_code")
    sp["vs_kl_median_pct"] = rhu((sp["price"] - sp["kl_median"]) / sp["kl_median"] * 100, 1)
    sp["price"] = rhu(sp["price"])
    sp["kl_median"] = rhu(sp["kl_median"])
    return sp


def basket_codes(df: pd.DataFrame) -> list[int]:
    return df["item_code"].value_counts().head(BASKET_SIZE).index.tolist()


def cheapest(sp: pd.DataFrame, codes: list[int], top: int = 3) -> pd.DataFrame:
    b = sp[sp["item_code"].isin(codes)].sort_values(["item", "price", "records"],
                                                     ascending=[True, True, False])
    b = b.groupby("item_code").head(top).copy()
    b["rank"] = b.groupby("item_code").cumcount() + 1
    return b[["item", "unit", "rank", "premise", "premise_type", "district",
              "price", "kl_median", "vs_kl_median_pct", "records"]]


def weekly(df: pd.DataFrame) -> pd.DataFrame:
    w = df.assign(week=df["date"].dt.to_period("W-SUN").dt.start_time)
    out = (w.groupby(["item_code", "item", "unit", "item_group", "week"])["price"]
             .agg(median="median", records="size").reset_index())
    out["median"] = rhu(out["median"])
    return out


def write_excel(df, kl, issues, mv, cheap, wk, path: Path) -> None:
    first, early_end, recent_start, last = windows(df)
    basket = wk[wk["item_code"].isin(basket_codes(df))]
    pivot = basket.pivot_table(index=["item", "unit"], columns="week", values="median")
    pivot.columns = [c.strftime("%d %b") for c in pivot.columns]

    with pd.ExcelWriter(path, engine="xlsxwriter") as xw:
        wb = xw.book
        h1 = wb.add_format({"bold": True, "font_size": 16})
        bold = wb.add_format({"bold": True})
        wrap = wb.add_format({"text_wrap": True, "valign": "top"})
        hdr = wb.add_format({"bold": True, "bg_color": "#1F4E78", "font_color": "white",
                             "border": 1, "text_wrap": True, "valign": "top"})
        up = wb.add_format({"font_color": "#C00000"})
        down = wb.add_format({"font_color": "#007A33"})

        # Summary
        ws = wb.add_worksheet("Summary")
        xw.sheets["Summary"] = ws
        ws.set_column(0, 0, 38); ws.set_column(1, 1, 60)
        ws.write(0, 0, "KL Grocery Price Tracker", h1)
        rows = [
            ("Area", f"{STATE} (shops only: {', '.join(sorted(RETAIL_TYPES))})"),
            ("Data period", f"{first:%d %b %Y} to {last:%d %b %Y}"),
            ("Comparison", f"first {WINDOW_DAYS} days ({first:%d %b}-{early_end:%d %b}) vs "
                           f"last {WINDOW_DAYS} days ({recent_start:%d %b}-{last:%d %b})"),
            ("Shops with prices", f"{df['premise_code'].nunique():,} of {len(kl):,} KL shops"),
            ("Grocery items tracked", f"{df['item_code'].nunique():,}"),
            ("Price records used", f"{len(df):,}"),
            ("Records set aside (Data Issues)", f"{len(issues):,}"),
            ("Items with enough data for % change", f"{len(mv):,} (min {MIN_OBS} records per window)"),
            ("Prices rising (>2%)", f"{(mv['change_pct'] > 2).sum():,}"),
            ("Prices falling (<-2%)", f"{(mv['change_pct'] < -2).sum():,}"),
        ]
        for i, (k, v) in enumerate(rows, start=2):
            ws.write(i, 0, k, bold); ws.write(i, 1, v)
        ws.write(len(rows) + 3, 0, "Source", bold)
        ws.write(len(rows) + 3, 1, SOURCE, wrap)
        ws.set_row(len(rows) + 3, 60)

        def table(name, frame, widths, note=None):
            start = 2 if note else 0
            frame.to_excel(xw, sheet_name=name, index=False, startrow=start)
            s = xw.sheets[name]
            if note:
                s.write(0, 0, note, bold)
            for j, col in enumerate(frame.columns):
                s.write(start, j, col, hdr)
                s.set_column(j, j, widths[j] if j < len(widths) else 14)
            s.freeze_panes(start + 1, 0)
            s.autofilter(start, 0, start + len(frame), len(frame.columns) - 1)
            return s, start

        cols = ["item", "unit", "item_group", "median_early", "median_recent",
                "change_rm", "change_pct", "size_early", "size_recent"]
        top_up = mv[mv["change_pct"] > 0].head(15)[cols]
        top_down = mv[mv["change_pct"] < 0].sort_values("change_pct").head(15)[cols]
        s, st = table("Rising Prices", top_up, [55, 8, 24, 13, 13, 11, 11, 11, 11],
                      "Biggest price increases (RM, median across KL shops)")
        s.conditional_format(st + 1, 6, st + len(top_up), 6, {"type": "no_blanks", "format": up})
        s, st = table("Falling Prices", top_down, [55, 8, 24, 13, 13, 11, 11, 11, 11],
                      "Biggest price drops (RM, median across KL shops)")
        s.conditional_format(st + 1, 6, st + len(top_down), 6, {"type": "no_blanks", "format": down})
        table("Cheapest Shops", cheap, [50, 8, 6, 38, 22, 16, 9, 10, 15, 9],
              f"3 cheapest KL shops for the {BASKET_SIZE} most-reported items (last {WINDOW_DAYS} days)")

        piv = pivot.reset_index()
        s, st = table("Weekly Prices", piv, [55, 8] + [10] * (len(piv.columns) - 2),
                      "Median price per week (RM), most-reported items")
        s.conditional_format(st + 1, 2, st + len(piv), len(piv.columns) - 1,
                             {"type": "3_color_scale", "min_color": "#63BE7B",
                              "mid_color": "#FFFFFF", "max_color": "#F8696B"})

        # Chart: weekly median for the 5 most-reported items
        ch = wb.add_chart({"type": "line"})
        for r in range(min(5, len(piv))):
            ch.add_series({"name": ["Weekly Prices", st + 1 + r, 0],
                           "categories": ["Weekly Prices", st, 2, st, len(piv.columns) - 1],
                           "values": ["Weekly Prices", st + 1 + r, 2, st + 1 + r, len(piv.columns) - 1],
                           "marker": {"type": "circle"}})
        ch.set_title({"name": "Weekly median price (RM) - top 5 items"})
        ch.set_size({"width": 900, "height": 380})
        ch.set_legend({"position": "bottom"})
        xw.sheets["Summary"].insert_chart(len(rows) + 6, 0, ch)

        iss = issues[["date", "premise", "item", "unit", "price", "item_median", "reason"]].copy()
        iss["date"] = iss["date"].dt.strftime("%Y-%m-%d")
        table("Data Issues", iss.sort_values(["item", "date"]), [11, 38, 50, 8, 9, 12, 32],
              "Price records not used in any calculation (kept here so nothing disappears silently)")


def main() -> None:
    OUT.mkdir(exist_ok=True)
    raw, kl = load()
    df, issues = split_outliers(raw)
    mv = movers(df)
    sp = store_prices(df)
    codes = basket_codes(df)
    cheap = cheapest(sp, codes)
    wk = weekly(df)

    write_excel(df, kl, issues, mv, cheap, wk, OUT / "KL_Price_Report.xlsx")
    # small tables for the Streamlit app (committed, so the demo works without downloading)
    mv.to_parquet(OUT / "movers.parquet", index=False)
    sp.to_parquet(OUT / "store_prices.parquet", index=False)
    wk.to_parquet(OUT / "weekly.parquet", index=False)
    first, _, _, last = windows(df)
    pd.DataFrame([{"first": first, "last": last, "records": len(df), "issues": len(issues),
                   "shops": df["premise_code"].nunique(), "items": df["item_code"].nunique(),
                   "basket": ",".join(map(str, codes))}]).to_parquet(OUT / "meta.parquet", index=False)

    print(f"KL shop price records: {len(raw):,}  used: {len(df):,}  set aside: {len(issues):,}")
    print(f"Period: {first:%Y-%m-%d} to {last:%Y-%m-%d} | shops {df['premise_code'].nunique()} | items {df['item_code'].nunique()}")
    print(f"Items with % change: {len(mv)} | rising >2%: {(mv.change_pct > 2).sum()} | falling <-2%: {(mv.change_pct < -2).sum()}")
    print("Top 3 rising:")
    for r in mv.head(3).itertuples():
        print(f"  {r.item} ({r.unit}): RM {r.median_early:.2f} -> RM {r.median_recent:.2f} ({r.change_pct:+.1f}%)")
    print(f"Saved -> {OUT / 'KL_Price_Report.xlsx'}")


if __name__ == "__main__":
    main()
