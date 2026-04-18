#!/usr/bin/env python3
from __future__ import annotations

import argparse
import csv
import re
from pathlib import Path

from catalog_tools import QUERY_FIELDS, connect_db, ensure_schema, fetch_catalog_rows, replace_query_rows

DEFAULT_EXCLUDE_TERMS = [
    "lot",
    "chaser",
    "pack",
    "chase",
    "pyt",
    "pyc",
    "complete",
    "break",
    "choose",
    "qty",
    "singles",
    "pick",
    "updated",
    "minimum",
]


def slugify(value: str) -> str:
    value = value.lower().strip()
    value = re.sub(r"[^a-z0-9]+", "-", value)
    value = re.sub(r"-{2,}", "-", value)
    return value.strip("-")


def load_cards(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def build_query(card: dict[str, str], year_text: str, set_text: str, exclude_terms: list[str]) -> str:
    player = (card.get("player") or "").strip()
    card_no = (card.get("card_no") or "").strip()
    negative_text = " ".join(f"-{term}" for term in exclude_terms if term)
    return " ".join(part for part in [year_text, set_text, player, card_no, negative_text] if part).strip()


def build_rows(cards: list[dict[str, str]], year_text: str, set_text: str, exclude_terms: list[str]) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for card in cards:
        card_key = (card.get("card_key") or "").strip()
        query_text = build_query(card, year_text=year_text, set_text=set_text, exclude_terms=exclude_terms)
        rows.append(
            {
                "query_id": card_key,
                "card_key": card_key,
                "card_no": (card.get("card_no") or "").strip(),
                "player": (card.get("player") or "").strip(),
                "set_name": (card.get("set_name") or "").strip(),
                "sheet_name": (card.get("sheet_name") or "").strip(),
                "query_text": query_text,
                "query_variant": "default",
                "query_slug": slugify(query_text),
                "enabled": "1",
            }
        )
    return rows


def build_rows_from_catalog(catalog_rows: list[dict[str, str]]) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for item in catalog_rows:
        item_id = (item.get("item_id") or "").strip()
        query_text = (item.get("query_text") or "").strip()
        rows.append(
            {
                "query_id": item_id,
                "card_key": item_id,
                "card_no": (item.get("card_no") or "").strip(),
                "player": (item.get("subject_name") or "").strip(),
                "set_name": (item.get("set_name") or "").strip(),
                "sheet_name": (item.get("subset") or "").strip(),
                "query_text": query_text,
                "query_variant": (item.get("query_variant") or "").strip() or "default",
                "query_slug": slugify(query_text),
                "enabled": (item.get("enabled") or "1").strip() or "1",
            }
        )
    return rows


def write_csv(path: Path, rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=QUERY_FIELDS)
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate reusable scrape queries from cards.csv")
    parser.add_argument("--cards", default="", help="Input cards CSV")
    parser.add_argument("--catalog", default="", help="Input catalog CSV")
    parser.add_argument("--db", default="", help="SQLite database path for catalog/state")
    parser.add_argument("--output", default="", help="Optional queries CSV export")
    parser.add_argument("--year-text", default="2025", help="Leading year text to include in queries")
    parser.add_argument("--set-text", default="topps chrome", help="Set text to include in queries")
    parser.add_argument(
        "--exclude-terms",
        default=",".join(DEFAULT_EXCLUDE_TERMS),
        help="Comma-separated negative query terms",
    )
    args = parser.parse_args()

    exclude_terms = [term.strip() for term in args.exclude_terms.split(",") if term.strip()]
    conn = None
    if args.db.strip():
        conn = connect_db(Path(args.db))
        ensure_schema(conn)
        rows = build_rows_from_catalog(fetch_catalog_rows(conn, enabled_only=True))
    elif args.catalog.strip():
        import csv

        with Path(args.catalog).open("r", encoding="utf-8", newline="") as f:
            rows = build_rows_from_catalog([row for row in csv.DictReader(f) if (row.get("enabled") or "1").strip() != "0"])
    elif args.cards.strip():
        cards = load_cards(Path(args.cards))
        rows = build_rows(cards, year_text=args.year_text, set_text=args.set_text, exclude_terms=exclude_terms)
    else:
        raise SystemExit("pass --db, --catalog, or --cards")
    if conn is not None:
        replace_query_rows(conn, rows)
    if args.output.strip():
        write_csv(Path(args.output), rows)
    if args.db.strip() and args.output.strip():
        print(f"wrote {len(rows)} queries -> {args.db} and {args.output}")
    elif args.db.strip():
        print(f"wrote {len(rows)} queries -> {args.db}")
    elif args.output.strip():
        print(f"wrote {len(rows)} queries -> {args.output}")
    else:
        raise SystemExit("pass either --db or --output")


if __name__ == "__main__":
    main()
