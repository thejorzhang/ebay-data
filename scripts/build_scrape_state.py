#!/usr/bin/env python3
from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path

from catalog_tools import SCRAPE_STATE_FIELDS, parse_sold_date, read_csv_rows, write_csv_rows


def main() -> None:
    parser = argparse.ArgumentParser(description="Build or refresh scrape_state.csv from raw scrape output")
    parser.add_argument("--raw", required=True, help="Raw scrape CSV input")
    parser.add_argument("--state", required=True, help="Scrape state CSV output")
    parser.add_argument("--catalog", default="", help="Optional catalog CSV to seed never-run rows")
    parser.add_argument("--id-column", default="query_id", help="Column in raw rows used to identify tracked items")
    args = parser.parse_args()

    raw_rows = read_csv_rows(Path(args.raw))
    state_by_id: dict[str, dict[str, str]] = {}
    counts = Counter()

    for row in raw_rows:
        item_id = (row.get(args.id_column) or "").strip()
        if not item_id:
            continue
        counts[item_id] += 1
        sold = parse_sold_date(row.get("sold_date", ""))
        sold_text = sold.isoformat() if sold else ""
        current = state_by_id.get(item_id)
        if current is None:
            state_by_id[item_id] = {
                "item_id": item_id,
                "last_sold_date_seen": sold_text,
                "last_scraped_at_utc": (row.get("scraped_at_utc") or "").strip(),
                "last_success_at_utc": (row.get("scraped_at_utc") or "").strip(),
                "last_run_id": "",
                "last_status": "ok",
                "error_count": "0",
                "last_error": "",
                "rows_last_run": "0",
                "rows_total_seen": "0",
            }
            current = state_by_id[item_id]
        if sold_text and sold_text > (current.get("last_sold_date_seen") or ""):
            current["last_sold_date_seen"] = sold_text
        scraped_at = (row.get("scraped_at_utc") or "").strip()
        if scraped_at > (current.get("last_scraped_at_utc") or ""):
            current["last_scraped_at_utc"] = scraped_at
            current["last_success_at_utc"] = scraped_at

    for item_id, count in counts.items():
        state_by_id[item_id]["rows_total_seen"] = str(count)
        state_by_id[item_id]["rows_last_run"] = str(count)

    if args.catalog:
        for row in read_csv_rows(Path(args.catalog)):
            item_id = (row.get("item_id") or "").strip()
            if item_id and item_id not in state_by_id:
                state_by_id[item_id] = {
                    "item_id": item_id,
                    "last_sold_date_seen": "",
                    "last_scraped_at_utc": "",
                    "last_success_at_utc": "",
                    "last_run_id": "",
                    "last_status": "never_run",
                    "error_count": "0",
                    "last_error": "",
                    "rows_last_run": "0",
                    "rows_total_seen": "0",
                }

    out_rows = sorted(state_by_id.values(), key=lambda row: row.get("item_id", ""))
    write_csv_rows(Path(args.state), SCRAPE_STATE_FIELDS, out_rows)
    print(f"wrote {len(out_rows)} scrape state rows -> {args.state}")


if __name__ == "__main__":
    main()
