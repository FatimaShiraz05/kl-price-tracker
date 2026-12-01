"""Streamlit dashboard for the KL Price Tracker.

Runs from the small tables in output/ (committed to the repo), so the live
demo needs no download and no AI model.   streamlit run app.py
"""
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

OUT = Path(__file__).parent / "output"
SOURCE = ("Data: PriceCatcher by KPDN and DOSM, via [data.gov.my](https://data.gov.my/data-catalogue/pricecatcher), "
          "licensed [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). "
          "Medians across Kuala Lumpur shops; restaurants and cooked food excluded.")

st.set_page_config(page_title="KL Grocery Price Tracker", page_icon="🛒", layout="wide")


@st.cache_data
def load():
    return (pd.read_parquet(OUT / "meta.parquet").iloc[0],
            pd.read_parquet(OUT / "movers.parquet"),
            pd.read_parquet(OUT / "store_prices.parquet"),
            pd.read_parquet(OUT / "weekly.parquet"))


if not (OUT / "meta.parquet").exists():
    st.error("No data yet. Run `python fetch_data.py` and then `python tracker.py`.")
    st.stop()

meta, mv, sp, wk = load()
st.title("🛒 KL Grocery Price Tracker")
st.caption(f"Official prices from {meta['first']:%d %b %Y} to {meta['last']:%d %b %Y}. {SOURCE}")

c1, c2, c3, c4 = st.columns(4)
c1.metric("Price records", f"{meta['records']:,}")
c2.metric("KL shops", f"{meta['shops']:,}")
c3.metric("Prices rising > 2%", int((mv["change_pct"] > 2).sum()))
c4.metric("Prices falling > 2%", int((mv["change_pct"] < -2).sum()))

tab1, tab2, tab3 = st.tabs(["📈 Price movers", "🏪 Cheapest shops", "🔎 Item history"])

with tab1:
    groups = ["All"] + sorted(mv["item_group"].dropna().unique())
    g = st.selectbox("Category", groups)
    m = mv if g == "All" else mv[mv["item_group"] == g]
    show = ["item", "unit", "median_early", "median_recent", "change_pct"]
    cfg = {
        "item": st.column_config.TextColumn("Item", width="medium"),
        "unit": st.column_config.TextColumn("Unit", width="small"),
        "median_early": st.column_config.NumberColumn("Before (RM)", format="%.2f"),
        "median_recent": st.column_config.NumberColumn("Now (RM)", format="%.2f"),
        "change_pct": st.column_config.NumberColumn("Change", format="%+.1f%%"),
    }
    left, right = st.columns(2)
    left.subheader("Rising")
    left.dataframe(m[m.change_pct > 0].head(10)[show], column_config=cfg,
                   hide_index=True, width="stretch")
    right.subheader("Falling")
    right.dataframe(m[m.change_pct < 0].sort_values("change_pct").head(10)[show], column_config=cfg,
                    hide_index=True, width="stretch")
    st.caption("Before = median of the first 2 weeks of data; Now = median of the last 2 weeks. "
               "Only items with at least 30 price checks in each period are shown.")

with tab2:
    items = sorted(sp["item"].unique())
    basket = sp[sp["item_code"].isin([int(x) for x in meta["basket"].split(",")])]["item"].unique()
    default = items.index(sorted(basket)[0]) if len(basket) else 0
    item = st.selectbox("Item", items, index=default, key="shop_item")
    districts = ["All"] + sorted(sp["district"].dropna().unique())
    d = st.selectbox("District", districts)
    s = sp[sp["item"] == item]
    if d != "All":
        s = s[s["district"] == d]
    s = s.sort_values(["price", "records"], ascending=[True, False])
    if s.empty:
        st.info("No shop reported this item in that district in the last 2 weeks.")
    else:
        best = s.iloc[0]
        st.success(f"Cheapest: **{best['premise']}** ({best['district']}) at **RM {best['price']:.2f}**, "
                   f"{abs(best['vs_kl_median_pct']):.1f}% {'below' if best['vs_kl_median_pct'] < 0 else 'above'} "
                   f"the KL median of RM {best['kl_median']:.2f}")
        st.dataframe(s[["premise", "premise_type", "district", "price", "vs_kl_median_pct", "records"]],
                     column_config={
                         "premise": st.column_config.TextColumn("Shop", width="medium"),
                         "premise_type": "Type", "district": "District",
                         "price": st.column_config.NumberColumn("Price (RM)", format="%.2f"),
                         "vs_kl_median_pct": st.column_config.NumberColumn("vs KL median", format="%+.1f%%"),
                         "records": "Price checks"},
                     hide_index=True, width="stretch")

with tab3:
    hist_items = sorted(wk["item"].unique())
    top_item = wk.groupby("item")["records"].sum().idxmax()
    item = st.selectbox("Item", hist_items, index=hist_items.index(top_item), key="hist_item")
    h = wk[wk["item"] == item]
    chart = (alt.Chart(h).mark_line(point=True)
             .encode(x=alt.X("week:T", title="Week"),
                     y=alt.Y("median:Q", title="Median price (RM)", scale=alt.Scale(zero=False)),
                     tooltip=[alt.Tooltip("week:T"), alt.Tooltip("median:Q", format=".2f"), "records"]))
    st.altair_chart(chart, width="stretch")
    st.caption("Weekly median across KL shops. 'records' = number of price checks that week.")

st.divider()
st.caption("Built by Fatima Shiraz · Python, pandas, Streamlit · "
           "[GitHub](https://github.com/FatimaShiraz05/kl-price-tracker)")
