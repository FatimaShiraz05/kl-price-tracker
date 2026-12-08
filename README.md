# KL Grocery Price Tracker

[![CI](https://github.com/FatimaShiraz05/kl-price-tracker/actions/workflows/ci.yml/badge.svg)](https://github.com/FatimaShiraz05/kl-price-tracker/actions/workflows/ci.yml)

**🔴 Live demo: [kl-price-tracker.streamlit.app](https://kl-price-tracker.streamlit.app)**

**▶ Animated demo, no install: [fatimashiraz05.github.io/kl-price-tracker](https://fatimashiraz05.github.io/kl-price-tracker/)** (replay of a real tested run)

Tracks official grocery prices across **Kuala Lumpur shops** using the government's open **PriceCatcher** data. It shows which prices are rising or falling and which shops are cheapest for each item. It produces an Excel report and a Streamlit dashboard.

![Dashboard](screenshots/dashboard.png)

## What it does for a business

A mini-market owner, a restaurant buyer or a household shopper in KL can see in one place:

- **Which items are getting more expensive**, so they can buy earlier or change suppliers. Example from the latest run: cucumber (timun) went from a median of **RM 4.70 to RM 6.90 per kg (+46.8%)** between mid-October and late November.
- **Which shops sell an item cheapest**, and how far below the KL median they are. Example: yellow onions at **RM 2.50/kg** at the cheapest shop vs a KL median of **RM 4.50**.
- **Weekly price history** for any of 300+ items.

The same approach works for any state in Malaysia, or for a client's own competitor list.

## Latest run (10 Oct – 1 Dec 2026)

| | |
|---|---|
| KL shop price records used | **363,113** |
| Records set aside as suspicious | **27** (listed with reasons, never silently dropped) |
| Shops / grocery items | **180 / 304** |
| Items with enough data for a % change | **244** |
| Rising > 2% / Falling > 2% | **35 / 31** |
| Independent checks | **ALL CHECKS PASSED** |

## The Excel report (`output/KL_Price_Report.xlsx`)

| Sheet | Contents |
|---|---|
| **Summary** | Period, coverage, KPIs, line chart of the 5 most-reported items, source and licence |
| **Rising Prices** / **Falling Prices** | Top 15 each: median price in the first vs last 2 weeks, change in RM and % |
| **Cheapest Shops** | 3 cheapest KL shops for the 20 most-reported items, with % vs KL median |
| **Weekly Prices** | Item × week median price table with a colour scale |
| **Data Issues** | Every price record that was not used, with the shop, date and the reason |

## How it works

1. `fetch_data.py` downloads the monthly PriceCatcher files and the item/shop lookup tables from data.gov.my. Files it already has are skipped, and it pauses between downloads.
2. `tracker.py` keeps only **shops in W.P. Kuala Lumpur** (restaurants, food courts and cooked food are excluded) and removes exact duplicates.
3. A price is set aside if it is **below 0.2× or above 5× the item's KL median** (typing errors such as RM 0.56 for 1 kg of garlic). These rows go to the Data Issues sheet.
4. It compares the **median of the first 14 days with the median of the last 14 days**. An item gets a % change only if it has at least 30 price checks in each period.
5. Money is rounded half-up (RM 10.945 → RM 10.95), the way a shop would round it.

### Checked, not assumed
`check_tracker.py` rebuilds the numbers **without pandas groupby**, using plain Python loops and `statistics.median`. It then compares them with the report:

```
PASS  clean records match (363,113)
PASS  set-aside records match (27)
PASS  used + set aside = all KL shop records
PASS  same 244 items have a % change
PASS  medians and % change identical for all 244 items
PASS  cheapest-shop price correct for all 20 basket items
PASS  sheet 'Summary' ... 'Data Issues' present and filled
ALL CHECKS PASSED
```

## Run it

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt

python fetch_data.py       # downloads the last 3 months (~5 MB)
python tracker.py          # builds output/KL_Price_Report.xlsx
python check_tracker.py    # independent checks
streamlit run app.py       # dashboard at http://localhost:8501
```

The dashboard reads the small tables in `output/`, which are committed to the repo. That means `streamlit run app.py` works straight after cloning, without downloading anything.

## Data source and licence

Prices come from **PriceCatcher**, published by the Ministry of Domestic Trade and Cost of Living (KPDN) and the Department of Statistics Malaysia (DOSM) on [data.gov.my](https://data.gov.my/data-catalogue/pricecatcher). The data is open under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), which allows reuse with attribution. data.gov.my's robots.txt allows all paths. Item names are in Malay, as published.

The data is collected by field staff. Some shops report only a few times, so prices are a guide and not a quote.

## Tech

Python · pandas · PyArrow · XlsxWriter · Streamlit · Altair
