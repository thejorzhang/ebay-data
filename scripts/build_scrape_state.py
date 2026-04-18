#!/usr/bin/env python3
from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path

from catalog_tools import (
    RAW_LISTINGS_TABLE,
    SCRAPE_STATE_FIELDS,
    connect_db,
    ensure_schema,
    fetch_catalog_rows,
    fetch_scrape_state_rows,
    parse_sold_date,
    read_csv_rows,
    upsert_scrape_state_rows,
    write_csv_rows,
)


def main() -> None:
    parser = argparse.ArgumentParser(description="Build or refresh scrape_state.csv from raw scrape output")
    parser.add_argument("--raw", default="", help="Optional raw scrape CSV input")
    parser.add_argument("--db", required=True, help="SQLite database path for catalog/state")
    parser.add_argument("--state", default="", help="Optional scrape state CSV export")
    parser.add_argument("--catalog", default="", help="Optional catalog CSV to seed never-run rows when DB is empty")
    parser.add_argument("--id-column", default="query_id", help="Column in raw rows used to identify tracked items")
    args = parser.parse_args()

    db_path = Path(args.db)
    conn = connect_db(db_path)
    ensure_schema(conn)

    if args.raw.strip():
        raw_rows = read_csv_rows(Path(args.raw))
    else:
        raw_rows = [
            {key: ("" if row[key] is None else str(row[key])) for key in row.keys()}
            for row in conn.execute(
                f"""
                SELECT query_id, set_name, card_no, player, sold_date, scraped_at_utc
                FROM {RAW_LISTINGS_TABLE}
                """
            ).fetchall()
        ]

    state_by_id: dict[str, dict[str, str]] = {}
    counts = Counter()
    legacy_id_to_key: dict[str, tuple[str, str, str]] = {}

    for row in raw_rows:
        item_id = (row.get(args.id_column) or "").strip()
        if not item_id:
            continue
        if item_id not in legacy_id_to_key:
            legacy_id_to_key[item_id] = (
                (row.get("set_name") or "").strip().lower(),
                (row.get("card_no") or "").strip().lower(),
                (row.get("player") or "").strip().lower(),
            )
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
    catalog_rows = fetch_catalog_rows(conn, enabled_only=False)
    known_ids = {row["item_id"] for row in catalog_rows}
    legacy_key_to_item_id = {
        (
            (row.get("set_name") or "").strip().lower(),
            (row.get("card_no") or "").strip().lower(),
            (row.get("subject_name") or "").strip().lower(),
        ): row["item_id"]
        for row in catalog_rows
    }
    filtered_rows: list[dict[str, str]] = []
    migrated_legacy = 0
    for row in out_rows:
        item_id = row["item_id"]
        if item_id in known_ids:
            filtered_rows.append(row)
            continue
        legacy_key = legacy_id_to_key.get(item_id, ("", "", ""))
        mapped_item_id = legacy_key_to_item_id.get(legacy_key)
        if mapped_item_id:
            migrated = dict(row)
            migrated["item_id"] = mapped_item_id
            filtered_rows.append(migrated)
            migrated_legacy += 1
    skipped_unknown = len(out_rows) - len(filtered_rows)
    upsert_scrape_state_rows(conn, filtered_rows)
    export_rows = fetch_scrape_state_rows(conn)
    if args.state:
        write_csv_rows(Path(args.state), SCRAPE_STATE_FIELDS, export_rows)
    print(
        f"wrote {len(export_rows)} scrape state rows -> {db_path} "
        f"migrated_legacy={migrated_legacy} skipped_unknown={skipped_unknown}"
    )


if __name__ == "__main__":
    main()
