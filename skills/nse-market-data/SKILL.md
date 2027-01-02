---
name: nse-market-data
description: Load and refresh NSE cash-equity (EQ) 2-year technical OHLCV/delivery data and Yahoo Finance fundamentals from dipakfirake/NSE_Tech_-_Fund-data-2years- for use with india-trader swing/delivery analysis.
---

# NSE Market Data Skill

Use this skill whenever the user asks for NSE stock scans, swing picks, CNC delivery analysis, or fundamentals checks using their maintained 2-year dataset.

## Data Source
- **GitHub repository:** `https://github.com/dipakfirake/NSE_Tech_-_Fund-data-2years-.git`
- **Technical dataset (EQ-only, rolling 2 years):**
  `data/technical/nse_master_2years.csv.gz`
  Columns: `SYMBOL`, `SERIES`, `DATE`, `OPEN`, `HIGH`, `LOW`, `CLOSE`, `LAST`, `PREV_CLOSE`, `VOLUME`, `DELIV_QTY`, `DELIV_PER`
- **Fundamentals dataset (annual & quarterly):**
  `data/fundamentals/nse_fundamentals_master.csv.gz`
  Key columns: `SYMBOL`, `STATEMENT_TYPE` (`INCOME_STATEMENT`, `BALANCE_SHEET`, `CASH_FLOW`), `PERIOD_TYPE` (`ANNUAL`, `QUARTERLY`), `FINANCIAL_PERIOD_END` (`YYYY-MM-DD`)

## Workflow
1. **Fetch latest data:** Clone or `git pull --depth=1` from `https://github.com/dipakfirake/NSE_Tech_-_Fund-data-2years-.git` (or fetch the raw `.csv.gz` files directly).
2. **Check freshness:** Verify `max(DATE)` in `data/technical/nse_master_2years.csv.gz` matches the latest NSE trading session before running `india-trader` / `india-swing`.
3. **Pass to `india-trader`:** Feed the normalized `EQ` technical rows into `india-swing` / `india-budget` / `india-risk`, and use `nse_fundamentals_master.csv.gz` as a sanity filter (revenue/profit trend, debt, etc.).
4. **Reminder:** Always note that corporate announcements, results dates, ex-dates, and SEBI actions must still be checked on NSE before placing any order.

## Updating Locally (Fallback)
If GitHub Actions is throttled by Yahoo Finance, run in a local clone:
```bash
pip install -r requirements.txt
python scripts/update_fundamentals.py
```
Then commit and push `data/fundamentals/nse_fundamentals_master.csv.gz`.
