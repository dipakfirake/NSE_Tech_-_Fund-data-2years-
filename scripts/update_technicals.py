from __future__ import annotations

import io
import time
import zipfile
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
DAILY = ROOT / "data" / "technical" / "daily"
MASTER = ROOT / "data" / "technical" / "nse_master_2years.csv.gz"
DAILY.mkdir(parents=True, exist_ok=True)

RAW_RETENTION_DAYS = 30

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36",
    "Accept": "text/csv,application/zip,*/*",
    "Referer": "https://www.nseindia.com/",
}


def fetch_day(d: date) -> bytes | None:
    ddmmyyyy = d.strftime("%d%m%Y")
    urls = [
        f"https://archives.nseindia.com/products/content/sec_bhavdata_full_{ddmmyyyy}.csv",
        f"https://nsearchives.nseindia.com/products/content/sec_bhavdata_full_{ddmmyyyy}.csv",
    ]
    session = requests.Session()
    session.headers.update(HEADERS)
    for url in urls:
        for attempt in range(3):
            try:
                r = session.get(url, timeout=30)
                if r.status_code == 404:
                    break
                if (
                    r.status_code == 200
                    and b"SYMBOL" in r.content[:5000].upper()
                    and len(r.content) > 1000
                ):
                    return r.content
            except requests.RequestException as exc:
                print(f"Fetch attempt failed for {d}: {exc}")
            time.sleep(2 * (attempt + 1))

    # Legacy ZIP fallback (the older archive may not exist for recent dates)
    yyyy, mon = d.strftime("%Y"), d.strftime("%b").upper()
    legacy = (
        f"https://archives.nseindia.com/content/historical/EQUITIES/"
        f"{yyyy}/{mon}/cm{d.strftime('%d%b%Y').upper()}bhav.csv.zip"
    )
    try:
        r = session.get(legacy, timeout=30)
        if r.status_code == 200 and zipfile.is_zipfile(io.BytesIO(r.content)):
            with zipfile.ZipFile(io.BytesIO(r.content)) as z:
                names = [n for n in z.namelist() if n.lower().endswith(".csv")]
                if names:
                    return z.read(names[0])
    except Exception as exc:
        print(f"Legacy fallback failed for {d}: {exc}")
    return None


def normalize(raw: bytes, d: date) -> pd.DataFrame:
    df = pd.read_csv(io.BytesIO(raw), skipinitialspace=True)
    df.columns = [str(c).strip().upper() for c in df.columns]
    rename = {
        "DATE1": "DATE",
        "TIMESTAMP": "DATE",
        "OPEN_PRICE": "OPEN",
        "HIGH_PRICE": "HIGH",
        "LOW_PRICE": "LOW",
        "CLOSE_PRICE": "CLOSE",
        "LAST_PRICE": "LAST",
        "TTL_TRD_QNTY": "VOLUME",
        "TOTTRDQTY": "VOLUME",
        "DELIV_QTY": "DELIV_QTY",
        "DELIV_PER": "DELIV_PER",
        "PREV_CLOSE": "PREV_CLOSE",
    }
    df = df.rename(columns=rename)
    if "DATE" not in df.columns:
        df["DATE"] = d.strftime("%d-%b-%Y")
    keep = [
        "SYMBOL",
        "SERIES",
        "DATE",
        "OPEN",
        "HIGH",
        "LOW",
        "CLOSE",
        "LAST",
        "PREV_CLOSE",
        "VOLUME",
        "DELIV_QTY",
        "DELIV_PER",
    ]
    for c in keep:
        if c not in df.columns:
            df[c] = pd.NA
    df = df[keep]
    df["DATE"] = pd.to_datetime(df["DATE"], errors="coerce", dayfirst=True)
    df["SYMBOL"] = df["SYMBOL"].astype("string").str.strip()
    df["SERIES"] = df["SERIES"].astype("string").str.strip()
    df = df.dropna(subset=["SYMBOL", "DATE"])
    # Cash-equity delivery series only; exclude ETFs/other series only if not EQ.
    df = df[df["SERIES"].eq("EQ")]
    for c in [
        "OPEN",
        "HIGH",
        "LOW",
        "CLOSE",
        "LAST",
        "PREV_CLOSE",
        "VOLUME",
        "DELIV_QTY",
        "DELIV_PER",
    ]:
        df[c] = pd.to_numeric(
            df[c].astype(str).str.replace(",", "", regex=False).str.strip(),
            errors="coerce",
        )
    return df


def prune_old_raw_files(today: date) -> int:
    raw_cutoff = today - timedelta(days=RAW_RETENTION_DAYS)
    pruned = 0
    for path in sorted(DAILY.glob("sec_bhavdata_full_*.csv")):
        try:
            d = datetime.strptime(path.stem.split("_")[-1], "%d%m%Y").date()
            if d < raw_cutoff:
                path.unlink()
                pruned += 1
        except Exception:
            continue
    return pruned


def main():
    today = date.today()
    # Fetch the most recent 10 calendar days. This covers weekends, holidays,
    # delayed archives and reruns without requiring a holiday calendar.
    dates = [today - timedelta(days=i) for i in range(10)]
    changed = 0
    for d in reversed(dates):
        if d.weekday() >= 5:
            continue
        out = DAILY / f"sec_bhavdata_full_{d.strftime('%d%m%Y')}.csv"
        if out.exists():
            continue
        raw = fetch_day(d)
        if raw is None:
            print(
                f"No report available for {d} (holiday, not yet published, or NSE blocked request)."
            )
            continue
        try:
            clean = normalize(raw, d)
            if clean.empty:
                print(f"Downloaded file for {d}, but no EQ rows; not saving.")
                continue
            out.write_bytes(raw)
            changed += 1
            print(f"Saved {out.name}: {len(clean)} EQ rows")
        except Exception as exc:
            print(f"Could not parse {d}; skipping: {exc}")

    # Build a rolling two-year normalized master from retained daily files.
    frames = []
    cutoff = pd.Timestamp.today().normalize() - pd.Timedelta(days=730)
    for path in sorted(DAILY.glob("sec_bhavdata_full_*.csv")):
        try:
            d = datetime.strptime(path.stem.split("_")[-1], "%d%m%Y").date()
            if pd.Timestamp(d) < cutoff:
                continue
            frames.append(normalize(path.read_bytes(), d))
        except Exception as exc:
            print(f"Skipping {path.name}: {exc}")

    # Preserve an imported two-year seed master (EQ-only) while adding newly fetched days.
    if MASTER.exists():
        try:
            seed = pd.read_csv(MASTER, compression="gzip")
            seed["DATE"] = pd.to_datetime(seed["DATE"], errors="coerce")
            seed["SYMBOL"] = seed["SYMBOL"].astype("string").str.strip()
            seed["SERIES"] = seed["SERIES"].astype("string").str.strip()
            seed = seed[seed["SERIES"].eq("EQ") & (seed["DATE"] >= cutoff)]
            if not seed.empty:
                frames.insert(0, seed)
                print(f"Included existing EQ master seed: {len(seed):,} rows")
        except Exception as exc:
            print(f"Could not read existing master seed: {exc}")

    if frames:
        master = pd.concat(frames, ignore_index=True)
        master = master.drop_duplicates(["SYMBOL", "SERIES", "DATE"], keep="last")
        master = master.sort_values(["SYMBOL", "DATE"])
        MASTER.parent.mkdir(parents=True, exist_ok=True)
        temp_file = MASTER.with_suffix(".csv.gz.tmp")
        master.to_csv(temp_file, index=False, compression="gzip", date_format="%Y-%m-%d")
        temp_file.replace(MASTER)
        latest = master["DATE"].max()
        latest_str = latest.strftime("%Y-%m-%d") if pd.notna(latest) else "unknown"
        print(
            f"Wrote {MASTER.name} with {len(master):,} rows, "
            f"{master['SYMBOL'].nunique():,} symbols, latest {latest_str}."
        )
    else:
        print(
            "No technical data available to build master. Check NSE access or seed the repository."
        )

    pruned = prune_old_raw_files(today)
    if pruned:
        print(f"Pruned {pruned} raw daily file(s) older than {RAW_RETENTION_DAYS} days.")
    print(f"New daily files downloaded: {changed}")


if __name__ == "__main__":
    main()
