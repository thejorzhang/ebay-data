#!/usr/bin/env python3
from __future__ import annotations

import csv
import re
import sqlite3
from datetime import date
from pathlib import Path

CATALOG_FIELDS = [
    "item_id",
    "category",
    "sport_or_game",
    "year",
    "brand",
    "set_name",
    "subset",
    "subject_name",
    "card_no",
    "team_or_franchise",
    "query_text",
    "query_variant",
    "enabled",
    "source_checklist",
    "notes",
]

SCRAPE_STATE_FIELDS = [
    "item_id",
    "last_sold_date_seen",
    "last_scraped_at_utc",
    "last_success_at_utc",
    "last_run_id",
    "last_status",
    "error_count",
    "last_error",
    "rows_last_run",
    "rows_total_seen",
]

QUERY_FIELDS = [
    "query_id",
    "card_key",
    "card_no",
    "player",
    "set_name",
    "sheet_name",
    "query_text",
    "query_variant",
    "query_slug",
    "enabled",
]

CATALOG_TABLE = "catalog"
SCRAPE_STATE_TABLE = "scrape_state"
QUERIES_TABLE = "queries"
RAW_LISTINGS_TABLE = "raw_listings"
PROCESSED_LISTINGS_TABLE = "processed_listings"
REJECTED_LISTINGS_TABLE = "rejected_listings"
SCRAPE_RUNS_TABLE = "scrape_runs"


def slugify(value: str) -> str:
    value = value.lower().strip()
    value = re.sub(r"[^a-z0-9]+", "-", value)
    value = re.sub(r"-{2,}", "-", value)
    return value.strip("-")


def read_csv_rows(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def write_csv_rows(path: Path, fieldnames: list[str], rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def connect_db(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def ensure_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        f"""
        CREATE TABLE IF NOT EXISTS {CATALOG_TABLE} (
            item_id TEXT PRIMARY KEY,
            category TEXT NOT NULL,
            sport_or_game TEXT NOT NULL,
            year TEXT,
            brand TEXT,
            set_name TEXT,
            subset TEXT,
            subject_name TEXT,
            card_no TEXT,
            team_or_franchise TEXT,
            query_text TEXT NOT NULL,
            query_variant TEXT NOT NULL DEFAULT 'default',
            enabled INTEGER NOT NULL DEFAULT 1,
            source_checklist TEXT,
            notes TEXT NOT NULL DEFAULT '',
            created_at_utc TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at_utc TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS idx_catalog_enabled ON {CATALOG_TABLE}(enabled);
        CREATE INDEX IF NOT EXISTS idx_catalog_grouping ON {CATALOG_TABLE}(category, sport_or_game, set_name);

        CREATE TABLE IF NOT EXISTS {SCRAPE_STATE_TABLE} (
            item_id TEXT PRIMARY KEY,
            last_sold_date_seen TEXT,
            last_scraped_at_utc TEXT,
            last_success_at_utc TEXT,
            last_run_id TEXT,
            last_status TEXT NOT NULL DEFAULT 'never_run',
            error_count INTEGER NOT NULL DEFAULT 0,
            last_error TEXT NOT NULL DEFAULT '',
            rows_last_run INTEGER NOT NULL DEFAULT 0,
            rows_total_seen INTEGER NOT NULL DEFAULT 0,
            updated_at_utc TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(item_id) REFERENCES {CATALOG_TABLE}(item_id) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS idx_scrape_state_status ON {SCRAPE_STATE_TABLE}(last_status);

        CREATE TABLE IF NOT EXISTS {QUERIES_TABLE} (
            query_id TEXT PRIMARY KEY,
            card_key TEXT NOT NULL,
            card_no TEXT,
            player TEXT,
            set_name TEXT,
            sheet_name TEXT,
            query_text TEXT NOT NULL,
            query_variant TEXT NOT NULL DEFAULT 'default',
            query_slug TEXT NOT NULL,
            enabled INTEGER NOT NULL DEFAULT 1,
            updated_at_utc TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(query_id) REFERENCES {CATALOG_TABLE}(item_id) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS idx_queries_enabled ON {QUERIES_TABLE}(enabled);
        CREATE INDEX IF NOT EXISTS idx_queries_set_name ON {QUERIES_TABLE}(set_name);

        CREATE TABLE IF NOT EXISTS {RAW_LISTINGS_TABLE} (
            dedupe_fingerprint TEXT PRIMARY KEY,
            source TEXT,
            query_id TEXT,
            query_text TEXT,
            query_variant TEXT,
            card_key TEXT,
            card_no TEXT,
            player TEXT,
            set_name TEXT,
            page TEXT,
            position_on_page TEXT,
            title TEXT,
            listing_id TEXT,
            sold_date TEXT,
            price TEXT,
            shipping TEXT,
            item_location TEXT,
            listing_type TEXT,
            bid_count TEXT,
            scraped_at_utc TEXT,
            url TEXT,
            scrape_run_id TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_raw_query_id ON {RAW_LISTINGS_TABLE}(query_id);
        CREATE INDEX IF NOT EXISTS idx_raw_listing_id ON {RAW_LISTINGS_TABLE}(listing_id);
        CREATE INDEX IF NOT EXISTS idx_raw_sold_date ON {RAW_LISTINGS_TABLE}(sold_date);

        CREATE TABLE IF NOT EXISTS {PROCESSED_LISTINGS_TABLE} (
            dedupe_fingerprint TEXT PRIMARY KEY,
            source TEXT,
            query_id TEXT,
            query_text TEXT,
            query_variant TEXT,
            card_key TEXT,
            card_no TEXT,
            player TEXT,
            set_name TEXT,
            title TEXT,
            listing_id TEXT,
            sold_date TEXT,
            price TEXT,
            shipping TEXT,
            item_location TEXT,
            total_price TEXT,
            listing_type TEXT,
            is_auction TEXT,
            bid_count TEXT,
            parallel TEXT,
            parallel_class TEXT,
            serial_no TEXT,
            serial_denom TEXT,
            scraped_at_utc TEXT,
            url TEXT,
            processed_at_utc TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_processed_query_id ON {PROCESSED_LISTINGS_TABLE}(query_id);
        CREATE INDEX IF NOT EXISTS idx_processed_sold_date ON {PROCESSED_LISTINGS_TABLE}(sold_date);

        CREATE TABLE IF NOT EXISTS {REJECTED_LISTINGS_TABLE} (
            dedupe_fingerprint TEXT PRIMARY KEY,
            source TEXT,
            query_id TEXT,
            query_text TEXT,
            query_variant TEXT,
            card_key TEXT,
            card_no TEXT,
            player TEXT,
            set_name TEXT,
            page TEXT,
            position_on_page TEXT,
            title TEXT,
            listing_id TEXT,
            sold_date TEXT,
            price TEXT,
            shipping TEXT,
            item_location TEXT,
            listing_type TEXT,
            bid_count TEXT,
            scraped_at_utc TEXT,
            url TEXT,
            reject_reason TEXT,
            processed_at_utc TEXT
        );

        CREATE TABLE IF NOT EXISTS {SCRAPE_RUNS_TABLE} (
            run_id TEXT PRIMARY KEY,
            component TEXT,
            started_at_utc TEXT,
            finished_at_utc TEXT,
            queries_attempted INTEGER,
            queries_with_rows INTEGER,
            zero_row_queries INTEGER,
            pages_fetched INTEGER,
            page_errors INTEGER,
            dns_errors INTEGER,
            challenge_like_pages INTEGER,
            tls_fallback_used INTEGER,
            tls_verify_errors INTEGER,
            parsed_items INTEGER,
            dropped_old_date INTEGER,
            rows_after_dedupe_this_run INTEGER,
            existing_rows_before_append INTEGER,
            new_unique_appended INTEGER,
            rows_written_total INTEGER,
            quality_flags TEXT,
            cutoff_mode TEXT,
            per_query_cutoffs_active INTEGER
        );
        """
    )
    ensure_column(conn, RAW_LISTINGS_TABLE, "item_location", "TEXT")
    ensure_column(conn, PROCESSED_LISTINGS_TABLE, "item_location", "TEXT")
    ensure_column(conn, REJECTED_LISTINGS_TABLE, "item_location", "TEXT")
    conn.commit()


def ensure_column(conn: sqlite3.Connection, table_name: str, column_name: str, column_type: str) -> None:
    existing = {
        row["name"]
        for row in conn.execute(f"PRAGMA table_info({table_name})").fetchall()
    }
    if column_name not in existing:
        conn.execute(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {column_type}")


def upsert_catalog_rows(conn: sqlite3.Connection, rows: list[dict[str, str]]) -> tuple[int, int]:
    inserted = 0
    updated = 0
    for row in rows:
        existing = conn.execute(
            f"SELECT enabled, notes FROM {CATALOG_TABLE} WHERE item_id = ?",
            (row["item_id"],),
        ).fetchone()
        enabled = int(existing["enabled"]) if existing is not None else int(row.get("enabled", "1") or "1")
        notes = existing["notes"] if existing is not None else row.get("notes", "")
        conn.execute(
            f"""
            INSERT INTO {CATALOG_TABLE} (
                item_id, category, sport_or_game, year, brand, set_name, subset, subject_name, card_no,
                team_or_franchise, query_text, query_variant, enabled, source_checklist, notes, updated_at_utc
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(item_id) DO UPDATE SET
                category=excluded.category,
                sport_or_game=excluded.sport_or_game,
                year=excluded.year,
                brand=excluded.brand,
                set_name=excluded.set_name,
                subset=excluded.subset,
                subject_name=excluded.subject_name,
                card_no=excluded.card_no,
                team_or_franchise=excluded.team_or_franchise,
                query_text=excluded.query_text,
                query_variant=excluded.query_variant,
                source_checklist=excluded.source_checklist,
                updated_at_utc=CURRENT_TIMESTAMP
            """,
            (
                row["item_id"],
                row["category"],
                row["sport_or_game"],
                row["year"],
                row["brand"],
                row["set_name"],
                row["subset"],
                row["subject_name"],
                row["card_no"],
                row["team_or_franchise"],
                row["query_text"],
                row["query_variant"],
                enabled,
                row["source_checklist"],
                notes,
            ),
        )
        if existing is None:
            inserted += 1
        else:
            updated += 1
    conn.commit()
    return inserted, updated


def fetch_catalog_rows(conn: sqlite3.Connection, enabled_only: bool = True) -> list[dict[str, str]]:
    where_clause = "WHERE enabled = 1" if enabled_only else ""
    rows = conn.execute(
        f"""
        SELECT item_id, category, sport_or_game, year, brand, set_name, subset, subject_name,
               card_no, team_or_franchise, query_text, query_variant, enabled, source_checklist, notes
        FROM {CATALOG_TABLE}
        {where_clause}
        ORDER BY item_id
        """
    ).fetchall()
    return [{key: ("" if row[key] is None else str(row[key])) for key in row.keys()} for row in rows]


def upsert_scrape_state_rows(conn: sqlite3.Connection, rows: list[dict[str, str]]) -> None:
    for row in rows:
        conn.execute(
            f"""
            INSERT INTO {SCRAPE_STATE_TABLE} (
                item_id, last_sold_date_seen, last_scraped_at_utc, last_success_at_utc,
                last_run_id, last_status, error_count, last_error, rows_last_run, rows_total_seen, updated_at_utc
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(item_id) DO UPDATE SET
                last_sold_date_seen=excluded.last_sold_date_seen,
                last_scraped_at_utc=excluded.last_scraped_at_utc,
                last_success_at_utc=excluded.last_success_at_utc,
                last_run_id=excluded.last_run_id,
                last_status=excluded.last_status,
                error_count=excluded.error_count,
                last_error=excluded.last_error,
                rows_last_run=excluded.rows_last_run,
                rows_total_seen=excluded.rows_total_seen,
                updated_at_utc=CURRENT_TIMESTAMP
            """,
            (
                row["item_id"],
                row["last_sold_date_seen"],
                row["last_scraped_at_utc"],
                row["last_success_at_utc"],
                row["last_run_id"],
                row["last_status"],
                int(row["error_count"]),
                row["last_error"],
                int(row["rows_last_run"]),
                int(row["rows_total_seen"]),
            ),
        )
    conn.commit()


def fetch_scrape_state_rows(conn: sqlite3.Connection) -> list[dict[str, str]]:
    rows = conn.execute(
        f"""
        SELECT item_id, last_sold_date_seen, last_scraped_at_utc, last_success_at_utc,
               last_run_id, last_status, error_count, last_error, rows_last_run, rows_total_seen
        FROM {SCRAPE_STATE_TABLE}
        ORDER BY item_id
        """
    ).fetchall()
    return [{key: ("" if row[key] is None else str(row[key])) for key in row.keys()} for row in rows]


def replace_query_rows(conn: sqlite3.Connection, rows: list[dict[str, str]]) -> None:
    conn.execute(f"DELETE FROM {QUERIES_TABLE}")
    for row in rows:
        conn.execute(
            f"""
            INSERT INTO {QUERIES_TABLE} (
                query_id, card_key, card_no, player, set_name, sheet_name,
                query_text, query_variant, query_slug, enabled, updated_at_utc
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            """,
            (
                row.get("query_id", ""),
                row.get("card_key", ""),
                row.get("card_no", ""),
                row.get("player", ""),
                row.get("set_name", ""),
                row.get("sheet_name", ""),
                row.get("query_text", ""),
                row.get("query_variant", "default") or "default",
                row.get("query_slug", ""),
                int((row.get("enabled") or "1").strip() or "1"),
            ),
        )
    conn.commit()


def fetch_query_rows(conn: sqlite3.Connection, enabled_only: bool = True) -> list[dict[str, str]]:
    where_clause = "WHERE enabled = 1" if enabled_only else ""
    rows = conn.execute(
        f"""
        SELECT query_id, card_key, card_no, player, set_name, sheet_name,
               query_text, query_variant, query_slug, enabled
        FROM {QUERIES_TABLE}
        {where_clause}
        ORDER BY query_id
        """
    ).fetchall()
    return [{key: ("" if row[key] is None else str(row[key])) for key in row.keys()} for row in rows]


def raw_dedupe_fingerprint(row: dict[str, str]) -> str:
    listing_id = (row.get("listing_id") or "").strip()
    if listing_id:
        return "|".join(
            [
                (row.get("query_id") or "").strip(),
                (row.get("page") or "").strip(),
                "listing_id",
                listing_id,
                "",
            ]
        )
    return "|".join(
        [
            (row.get("query_id") or "").strip(),
            (row.get("page") or "").strip(),
            "fallback",
            (row.get("title") or "").strip().lower(),
            (row.get("price") or "").strip(),
        ]
    )


def processed_dedupe_fingerprint(row: dict[str, str]) -> str:
    listing_id = (row.get("listing_id") or "").strip()
    if listing_id:
        return f"listing_id|{listing_id}"
    return "|".join(
        [
            (row.get("card_key") or "").strip().lower(),
            (row.get("title") or "").strip().lower(),
            (row.get("sold_date") or "").strip(),
            (row.get("price") or "").strip(),
        ]
    )


def fetch_existing_raw_state(
    conn: sqlite3.Connection,
    *,
    need_seen: bool,
    need_query_cutoffs: bool,
) -> tuple[int, set[tuple[str, str, str, str, str]], date | None, dict[str, date]]:
    count = conn.execute(f"SELECT COUNT(*) FROM {RAW_LISTINGS_TABLE}").fetchone()[0]
    seen: set[tuple[str, str, str, str, str]] = set()
    latest: date | None = None
    query_cutoffs: dict[str, date] = {}

    if need_seen:
        for row in conn.execute(
            f"SELECT query_id, page, listing_id, title, price FROM {RAW_LISTINGS_TABLE}"
        ):
            listing_id = row["listing_id"] or ""
            if listing_id:
                seen.add((row["query_id"] or "", row["page"] or "", "listing_id", listing_id, ""))
            else:
                seen.add((row["query_id"] or "", row["page"] or "", "fallback", (row["title"] or "").lower(), row["price"] or ""))

    if need_query_cutoffs:
        for row in conn.execute(
            f"SELECT item_id, last_sold_date_seen FROM {SCRAPE_STATE_TABLE} WHERE last_sold_date_seen IS NOT NULL AND last_sold_date_seen != ''"
        ):
            sold = parse_sold_date(row["last_sold_date_seen"] or "")
            if sold:
                query_cutoffs[row["item_id"]] = sold
                if latest is None or sold > latest:
                    latest = sold
    else:
        row = conn.execute(f"SELECT MAX(sold_date) AS max_sold_date FROM {RAW_LISTINGS_TABLE}").fetchone()
        latest = parse_sold_date(row["max_sold_date"] or "") if row else None
    return count, seen, latest, query_cutoffs


def upsert_raw_rows(conn: sqlite3.Connection, rows: list[dict[str, str]], *, run_id: str) -> int:
    inserted = 0
    for row in rows:
        fingerprint = raw_dedupe_fingerprint(row)
        cur = conn.execute(
            f"""
            INSERT OR IGNORE INTO {RAW_LISTINGS_TABLE} (
                dedupe_fingerprint, source, query_id, query_text, query_variant, card_key, card_no, player,
                set_name, page, position_on_page, title, listing_id, sold_date, price, shipping, item_location,
                listing_type, bid_count, scraped_at_utc, url, scrape_run_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                fingerprint,
                row.get("source", ""),
                row.get("query_id", ""),
                row.get("query_text", ""),
                row.get("query_variant", ""),
                row.get("card_key", ""),
                row.get("card_no", ""),
                row.get("player", ""),
                row.get("set_name", ""),
                row.get("page", ""),
                row.get("position_on_page", ""),
                row.get("title", ""),
                row.get("listing_id", ""),
                row.get("sold_date", ""),
                row.get("price", ""),
                row.get("shipping", ""),
                row.get("item_location", ""),
                row.get("listing_type", ""),
                row.get("bid_count", ""),
                row.get("scraped_at_utc", ""),
                row.get("url", ""),
                run_id,
            ),
        )
        if cur.rowcount:
            inserted += 1
    conn.commit()
    return inserted


def replace_processed_tables(
    conn: sqlite3.Connection,
    *,
    kept_rows: list[dict[str, str]],
    rejected_rows: list[dict[str, str]],
    processed_at_utc: str,
) -> None:
    conn.execute(f"DELETE FROM {PROCESSED_LISTINGS_TABLE}")
    conn.execute(f"DELETE FROM {REJECTED_LISTINGS_TABLE}")
    for row in kept_rows:
        conn.execute(
            f"""
            INSERT INTO {PROCESSED_LISTINGS_TABLE} (
                dedupe_fingerprint, source, query_id, query_text, query_variant, card_key, card_no, player,
                set_name, title, listing_id, sold_date, price, shipping, item_location, total_price, listing_type,
                is_auction, bid_count, parallel, parallel_class, serial_no, serial_denom, scraped_at_utc, url, processed_at_utc
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                processed_dedupe_fingerprint(row),
                row.get("source", ""),
                row.get("query_id", ""),
                row.get("query_text", ""),
                row.get("query_variant", ""),
                row.get("card_key", ""),
                row.get("card_no", ""),
                row.get("player", ""),
                row.get("set_name", ""),
                row.get("title", ""),
                row.get("listing_id", ""),
                row.get("sold_date", ""),
                row.get("price", ""),
                row.get("shipping", ""),
                row.get("item_location", ""),
                row.get("total_price", ""),
                row.get("listing_type", ""),
                row.get("is_auction", ""),
                row.get("bid_count", ""),
                row.get("parallel", ""),
                row.get("parallel_class", ""),
                row.get("serial_no", ""),
                row.get("serial_denom", ""),
                row.get("scraped_at_utc", ""),
                row.get("url", ""),
                processed_at_utc,
            ),
        )
    for row in rejected_rows:
        conn.execute(
            f"""
            INSERT INTO {REJECTED_LISTINGS_TABLE} (
                dedupe_fingerprint, source, query_id, query_text, query_variant, card_key, card_no, player,
                set_name, page, position_on_page, title, listing_id, sold_date, price, shipping, item_location,
                listing_type, bid_count, scraped_at_utc, url, reject_reason, processed_at_utc
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                raw_dedupe_fingerprint(row),
                row.get("source", ""),
                row.get("query_id", ""),
                row.get("query_text", ""),
                row.get("query_variant", ""),
                row.get("card_key", ""),
                row.get("card_no", ""),
                row.get("player", ""),
                row.get("set_name", ""),
                row.get("page", ""),
                row.get("position_on_page", ""),
                row.get("title", ""),
                row.get("listing_id", ""),
                row.get("sold_date", ""),
                row.get("price", ""),
                row.get("shipping", ""),
                row.get("item_location", ""),
                row.get("listing_type", ""),
                row.get("bid_count", ""),
                row.get("scraped_at_utc", ""),
                row.get("url", ""),
                row.get("reject_reason", ""),
                processed_at_utc,
            ),
        )
    conn.commit()


def insert_scrape_run(conn: sqlite3.Connection, run_stats: dict[str, int | str], *, component: str) -> None:
    conn.execute(
        f"""
        INSERT OR REPLACE INTO {SCRAPE_RUNS_TABLE} (
            run_id, component, started_at_utc, finished_at_utc, queries_attempted, queries_with_rows, zero_row_queries,
            pages_fetched, page_errors, dns_errors, challenge_like_pages, tls_fallback_used, tls_verify_errors,
            parsed_items, dropped_old_date, rows_after_dedupe_this_run, existing_rows_before_append, new_unique_appended,
            rows_written_total, quality_flags, cutoff_mode, per_query_cutoffs_active
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            run_stats.get("run_id", ""),
            component,
            run_stats.get("started_at_utc", ""),
            run_stats.get("finished_at_utc", ""),
            int(run_stats.get("queries_attempted", 0)),
            int(run_stats.get("queries_with_rows", 0)),
            int(run_stats.get("zero_row_queries", 0)),
            int(run_stats.get("pages_fetched", 0)),
            int(run_stats.get("page_errors", 0)),
            int(run_stats.get("dns_errors", 0)),
            int(run_stats.get("challenge_like_pages", 0)),
            int(run_stats.get("tls_fallback_used", 0)),
            int(run_stats.get("tls_verify_errors", 0)),
            int(run_stats.get("parsed_items", 0)),
            int(run_stats.get("dropped_old_date", 0)),
            int(run_stats.get("rows_after_dedupe_this_run", 0)),
            int(run_stats.get("existing_rows_before_append", 0)),
            int(run_stats.get("new_unique_appended", 0)),
            int(run_stats.get("rows_written_total", 0)),
            str(run_stats.get("quality_flags", "")),
            str(run_stats.get("cutoff_mode", "")),
            int(run_stats.get("per_query_cutoffs_active", 0)),
        ),
    )
    conn.commit()


def mark_scrape_attempts(
    conn: sqlite3.Connection,
    *,
    item_ids: list[str],
    run_id: str,
    scraped_at_utc: str,
    status: str = "ok",
) -> None:
    for item_id in item_ids:
        conn.execute(
            f"""
            INSERT INTO {SCRAPE_STATE_TABLE} (
                item_id, last_scraped_at_utc, last_success_at_utc, last_run_id, last_status, error_count, last_error,
                rows_last_run, rows_total_seen, updated_at_utc
            ) VALUES (?, ?, ?, ?, ?, 0, '', 0, 0, CURRENT_TIMESTAMP)
            ON CONFLICT(item_id) DO UPDATE SET
                last_scraped_at_utc=excluded.last_scraped_at_utc,
                last_success_at_utc=excluded.last_success_at_utc,
                last_run_id=excluded.last_run_id,
                last_status=excluded.last_status,
                updated_at_utc=CURRENT_TIMESTAMP
            """,
            (item_id, scraped_at_utc, scraped_at_utc, run_id, status),
        )
    conn.commit()


def update_scrape_state_from_raw_rows(
    conn: sqlite3.Connection,
    *,
    rows: list[dict[str, str]],
    run_id: str,
    scraped_at_utc: str,
) -> None:
    if not rows:
        return
    latest_by_item: dict[str, date] = {}
    counts: dict[str, int] = {}
    for row in rows:
        item_id = (row.get("query_id") or "").strip()
        if not item_id:
            continue
        counts[item_id] = counts.get(item_id, 0) + 1
        sold = parse_sold_date(row.get("sold_date", ""))
        if sold and (item_id not in latest_by_item or sold > latest_by_item[item_id]):
            latest_by_item[item_id] = sold
    for item_id, count in counts.items():
        sold_text = latest_by_item[item_id].isoformat() if item_id in latest_by_item else ""
        existing = conn.execute(
            f"SELECT rows_total_seen, last_sold_date_seen FROM {SCRAPE_STATE_TABLE} WHERE item_id = ?",
            (item_id,),
        ).fetchone()
        existing_total = int(existing["rows_total_seen"]) if existing is not None and existing["rows_total_seen"] is not None else 0
        existing_sold = existing["last_sold_date_seen"] if existing is not None else ""
        if existing_sold and sold_text and existing_sold > sold_text:
            sold_text = existing_sold
        conn.execute(
            f"""
            INSERT INTO {SCRAPE_STATE_TABLE} (
                item_id, last_sold_date_seen, last_scraped_at_utc, last_success_at_utc, last_run_id,
                last_status, error_count, last_error, rows_last_run, rows_total_seen, updated_at_utc
            ) VALUES (?, ?, ?, ?, ?, 'ok', 0, '', ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(item_id) DO UPDATE SET
                last_sold_date_seen=excluded.last_sold_date_seen,
                last_scraped_at_utc=excluded.last_scraped_at_utc,
                last_success_at_utc=excluded.last_success_at_utc,
                last_run_id=excluded.last_run_id,
                last_status='ok',
                rows_last_run=excluded.rows_last_run,
                rows_total_seen=excluded.rows_total_seen,
                updated_at_utc=CURRENT_TIMESTAMP
            """,
            (item_id, sold_text, scraped_at_utc, scraped_at_utc, run_id, count, existing_total + count),
        )
    conn.commit()


def infer_year(text: str, fallback: str = "") -> str:
    match = re.search(r"(19|20)\d{2}", text or "")
    return match.group(0) if match else fallback


def build_item_id(
    *,
    category: str,
    sport_or_game: str,
    year: str,
    brand: str,
    set_name: str,
    subject_name: str,
    card_no: str,
) -> str:
    parts = [
        slugify(category),
        slugify(sport_or_game),
        slugify(year),
        slugify(brand),
        slugify(set_name),
        slugify(subject_name),
        slugify(card_no),
    ]
    return "_".join(part for part in parts if part)


def parse_sold_date(value: str) -> date | None:
    text = (value or "").strip()
    if not text:
        return None
    from datetime import datetime

    for fmt in ("%b %d, %Y", "%Y-%m-%d", "%m/%d/%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None
