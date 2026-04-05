#!/usr/bin/env python3
from __future__ import annotations

import csv
import re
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
