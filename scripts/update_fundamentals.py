from __future__ import annotations

import os
import time
from pathlib import Path

import pandas as pd
import yfinance as yf

ROOT = Path(__file__).resolve().parents[1]

TECH = ROOT / "data" / "technical" / "nse_master_2years.csv.gz"
OUT = ROOT / "data" / "fundamentals" / "nse_fundamentals_master.csv.gz"

OUT.parent.mkdir(parents=True, exist_ok=True)

KEYS = [
    "SYMBOL",
    "STATEMENT_TYPE",
    "PERIOD_TYPE",
    "FINANCIAL_PERIOD_END",
]

MAX_SECONDS = 4.5 * 3600


def write_summary(line: str) -> None:
    print(line)
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY", "").strip()
    if summary_path:
        try:
            with open(summary_path, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError as exc:
            print(f"Warning: could not write GITHUB_STEP_SUMMARY: {exc}")


def statement_rows(
    statement: pd.DataFrame | None,
    symbol: str,
    statement_type: str,
    period_type: str,
) -> pd.DataFrame:
    if statement is None or statement.empty:
        return pd.DataFrame()

    df = statement.T.copy()
    df.index = pd.to_datetime(df.index, errors="coerce")
    df = df.loc[df.index.notna()]
    if df.empty:
        return pd.DataFrame()

    df.index.name = "FINANCIAL_PERIOD_END"
    df = df.reset_index()
    df["FINANCIAL_PERIOD_END"] = pd.to_datetime(
        df["FINANCIAL_PERIOD_END"], errors="coerce"
    ).dt.strftime("%Y-%m-%d")
    df = df.dropna(subset=["FINANCIAL_PERIOD_END"])

    df["SYMBOL"] = symbol
    df["STATEMENT_TYPE"] = statement_type
    df["PERIOD_TYPE"] = period_type
    return df


def load_existing_fundamentals() -> pd.DataFrame | None:
    if not OUT.exists():
        return None

    print("Loading existing fundamentals...")
    old_data = pd.read_csv(OUT, compression="gzip", low_memory=False)

    # Migrate legacy schema (FINANCIAL_YEAR -> FINANCIAL_PERIOD_END + PERIOD_TYPE)
    if "FINANCIAL_PERIOD_END" not in old_data.columns and "FINANCIAL_YEAR" in old_data.columns:
        old_data["FINANCIAL_PERIOD_END"] = old_data["FINANCIAL_YEAR"]
        old_data["PERIOD_TYPE"] = "ANNUAL"
        old_data = old_data.drop(columns=["FINANCIAL_YEAR"], errors="ignore")

    if "PERIOD_TYPE" not in old_data.columns:
        old_data["PERIOD_TYPE"] = "ANNUAL"

    old_data["FINANCIAL_PERIOD_END"] = pd.to_datetime(
        old_data["FINANCIAL_PERIOD_END"], errors="coerce"
    ).dt.strftime("%Y-%m-%d")
    old_data = old_data.dropna(subset=["SYMBOL", "STATEMENT_TYPE", "PERIOD_TYPE", "FINANCIAL_PERIOD_END"])
    for col in ["SYMBOL", "STATEMENT_TYPE", "PERIOD_TYPE"]:
        old_data[col] = old_data[col].astype(str).str.strip()

    return old_data


def main() -> None:
    if not TECH.exists():
        raise SystemExit(f"Missing technical dataset: {TECH}")

    limit_raw = os.environ.get("FUNDAMENTALS_LIMIT", "").strip()
    limit = int(limit_raw) if limit_raw.isdigit() and int(limit_raw) > 0 else 0
    dry_run = limit > 0

    print("Reading technical master...")
    tech = pd.read_csv(TECH, compression="gzip", usecols=["SYMBOL", "SERIES"])
    tech = tech[tech["SERIES"].astype(str).str.strip() == "EQ"]

    all_symbols = sorted(
        {str(s).strip() for s in tech["SYMBOL"].dropna() if str(s).strip()}
    )
    total_eq = len(all_symbols)
    symbols = (
        all_symbols[:: max(1, total_eq // limit)][:limit] if dry_run else all_symbols
    )
    print(f"EQ stocks identified: {total_eq} (processing {len(symbols)}, dry_run={dry_run})")

    records: list[pd.DataFrame] = []
    failures: list[tuple[str, str]] = []
    succeeded_symbols = 0

    attributes = [
        ("financials", "INCOME_STATEMENT", "ANNUAL"),
        ("balance_sheet", "BALANCE_SHEET", "ANNUAL"),
        ("cashflow", "CASH_FLOW", "ANNUAL"),
        ("quarterly_financials", "INCOME_STATEMENT", "QUARTERLY"),
        ("quarterly_balance_sheet", "BALANCE_SHEET", "QUARTERLY"),
        ("quarterly_cashflow", "CASH_FLOW", "QUARTERLY"),
    ]

    start_ts = time.monotonic()
    stopped_early = False

    for i, symbol in enumerate(symbols, 1):
        if not dry_run and (time.monotonic() - start_ts) >= MAX_SECONDS:
            print(f"Time budget reached ({MAX_SECONDS / 3600:.1f}h) at symbol {i - 1}/{len(symbols)}.")
            stopped_early = True
            break

        got_symbol = False
        try:
            ticker = yf.Ticker(f"{symbol}.NS")
            for attr, label, period in attributes:
                try:
                    statement = getattr(ticker, attr)
                    rows = statement_rows(statement, symbol, label, period)
                    if not rows.empty:
                        records.append(rows)
                        got_symbol = True
                except Exception as exc:
                    print(f"Warning: {symbol} {attr}: {exc}")
        except Exception as exc:
            failures.append((symbol, str(exc)))
            print(f"Failed: {symbol}: {exc}")

        if got_symbol:
            succeeded_symbols += 1

        if i % 25 == 0:
            print(f"Progress: {i}/{len(symbols)}")

        time.sleep(0.5)

    elapsed = max(time.monotonic() - start_ts, 0.1)
    processed = len(symbols) if not stopped_early else max(i - 1, 1)
    success_pct = (succeeded_symbols / processed) * 100.0 if processed else 0.0
    projected_hours = (elapsed / processed) * total_eq / 3600.0 if processed else 0.0

    if dry_run:
        write_summary(
            f"Fundamentals report (dry-run {processed}/{total_eq}): "
            f"{succeeded_symbols}/{processed} symbols returned data ({success_pct:.1f}%), "
            f"{len(failures)} error(s), elapsed {elapsed:.1f}s, "
            f"projected full runtime ~{projected_hours:.2f}h. Saved nothing."
        )
        return

    if not records:
        write_summary(
            f"Fundamentals report (full): 0/{processed} symbols returned data; "
            f"existing dataset preserved."
        )
        raise SystemExit("No fundamentals collected. Existing dataset preserved.")

    print("Combining downloaded fundamentals...")
    new_data = pd.concat(records, ignore_index=True, sort=False)
    new_symbols = new_data["SYMBOL"].nunique()
    print(f"Successfully retrieved: {new_symbols} symbols")

    old_data = load_existing_fundamentals()
    if old_data is not None and not old_data.empty:
        print("Merging existing and newly downloaded records (additive)...")
        non_empty = [df for df in (old_data, new_data) if not df.empty]
        result = pd.concat(non_empty, ignore_index=True, sort=False)
    else:
        result = new_data

    result = result.drop_duplicates(subset=KEYS, keep="last")
    result = result.sort_values(
        ["SYMBOL", "STATEMENT_TYPE", "PERIOD_TYPE", "FINANCIAL_PERIOD_END"]
    )

    temp_file = OUT.with_suffix(".csv.gz.tmp")
    result.to_csv(temp_file, index=False, compression="gzip")
    temp_file.replace(OUT)

    unique_out = result["SYMBOL"].nunique()
    print("\nSUCCESS!")
    print(f"Saved {len(result):,} rows for {unique_out:,} symbols to {OUT}")

    write_summary(
        f"Fundamentals report (full): {succeeded_symbols}/{processed} symbols returned data "
        f"({success_pct:.1f}%), {len(failures)} error(s), runtime {elapsed / 60:.1f}m, "
        f"saved {len(result):,} rows for {unique_out:,} symbols."
    )

    if failures:
        pd.DataFrame(failures, columns=["SYMBOL", "ERROR"]).to_csv(
            ROOT / "data" / "fundamentals" / "fetch_errors.csv",
            index=False,
        )
        print(f"Failed symbols: {len(failures)}")

    print("Fundamentals update completed.")


if __name__ == "__main__":
    main()
