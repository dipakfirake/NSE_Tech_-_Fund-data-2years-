# India Trader – automatic NSE cash-equity data updater

This repository is a **data bridge** for a chat-based analysis workflow. It does not place trades and does not connect to Zerodha/Kite.

## What it updates

- **Technicals:** NSE Full Bhavcopy and Security-wise Delivery CSV (`sec_bhavdata_full_*.csv`), daily on weekdays after the market close. It stores individual daily source files and rebuilds a rolling two-year compressed master.
- **Fundamentals:** Yahoo Finance annual and quarterly income statements, balance sheets and cash-flow statements, weekly. Yahoo Finance is an unofficial source; coverage and history vary by symbol.

NSE currently lists the Full Bhavcopy and Security Deliverable data report on its All Reports page. The script uses the dated CSV archive URL first, with the older ZIP archive as a fallback. NSE can change access rules, URLs or report formats; a failed fetch is logged and no prices are fabricated.

## Important: seed your existing two-year history first

The workflow only fetches recent days. It cannot magically reconstruct two years of past data on its first run.

1. Create a **public** GitHub repository (for example `india-trader-market-data`).
2. Upload this package's files to the repository root.
3. Copy your existing `nse_master_2years.csv` into:
   `data/technical/nse_master_2years.csv`
4. If that file is very large, compress it with gzip and name it:
   `data/technical/nse_master_2years.csv.gz`
   The updater expects the gzip form. To create it on Windows PowerShell, easiest is to use Python:
   `python -c "import gzip,shutil; f=open('nse_master_2years.csv','rb'); g=gzip.open('nse_master_2years.csv.gz','wb'); shutil.copyfileobj(f,g); g.close(); f.close()"`
5. Commit and push the repository.

The updater reads the existing compressed master as a seed, merges newly downloaded daily files, removes duplicates, and writes the refreshed rolling two-year master. The first run therefore retains your imported history.\n\n## Enable and run

- GitHub → repository → **Actions** → enable workflows if prompted.
- Open **Update NSE cash-market data** → **Run workflow** for a first manual test.
- Weekday technical refresh runs at 18:00 IST (12:30 UTC).
- Weekly fundamentals refresh runs Saturday at 18:30 IST (13:00 UTC).
- Check the Actions run log. If NSE blocks GitHub-hosted runners, the workflow will report that no file was available. It will not invent data.

## Raw links to give ChatGPT

After the first successful run, replace `YOUR-USERNAME/YOUR-REPO`:

- Technical master (gzip):  
  `https://raw.githubusercontent.com/YOUR-USERNAME/YOUR-REPO/main/data/technical/nse_master_2years.csv.gz`
- Fundamentals master (gzip):  
  `https://raw.githubusercontent.com/YOUR-USERNAME/YOUR-REPO/main/data/fundamentals/nse_fundamentals_master.csv.gz`

In ChatGPT, share the public repository URL and the raw file URLs. ChatGPT must actually be able to retrieve them in the current session before analysis; a link alone does not guarantee access.

## Limits and data-quality cautions

- GitHub Actions schedules are not exact-time guarantees; jobs can be delayed. Check the latest date inside the data, not just the last workflow time.
- NSE may block cloud-hosted IPs, change report endpoints, or publish a report late. A failed job is possible.
- The daily technical feed is end-of-day cash-equity data, not live/intraday bars.
- The fundamentals source is Yahoo Finance via `yfinance`, not an official NSE/BSE filing feed. Some tickers have no data; statement fields differ; Yahoo history is often much shorter than 15 years.
- This project is for research/education. It does not provide investment advice or execute orders.
- Public repository means anyone can read the market-data files. Do not put credentials, personal data, broker tokens, or private files in it.
