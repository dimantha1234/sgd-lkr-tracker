#!/usr/bin/env python3
"""
Backfill daily mid-market SGD -> LKR history so the chart has context from day one.
Sampath's own past rates aren't available from any free source, so the page estimates
them from this history using the bank's average gap once real readings come in.

Usage: python scripts/seed_history.py 180
"""
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fetch_rates import CCY, get_json, load_rows, num, save_rows  # noqa: E402


def mid_on(day):
    c = CCY.lower()
    urls = [
        f"https://cdn.jsdelivr.net/npm/@fawazahmed0/currency-api@{day}/v1/currencies/{c}.min.json",
        f"https://{day}.currency-api.pages.dev/v1/currencies/{c}.min.json",
    ]
    for url in urls:
        try:
            return num(get_json(url)[c]["lkr"])
        except Exception:  # noqa: BLE001
            continue
    return None


def main():
    days = int(sys.argv[1]) if len(sys.argv) > 1 else 180
    rows = load_rows()
    have = {r["t"][:10] for r in rows if r.get("mid") is not None}
    today = dt.datetime.now(dt.timezone.utc).date()
    added = missed = 0
    for i in range(days, 0, -1):
        day = (today - dt.timedelta(days=i)).isoformat()
        if day in have:
            continue
        v = mid_on(day)
        if v:
            rows.append({"t": f"{day}T06:00:00Z", "mid": round(v, 4), "src": "seed"})
            added += 1
        else:
            missed += 1
    save_rows(rows)
    print(f"Backfilled {added} days of mid-market history ({missed} days unavailable).")


if __name__ == "__main__":
    main()
