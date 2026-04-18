#!/usr/bin/env python3
from __future__ import annotations

import argparse
from pathlib import Path

from catalog_tools import (
    CATALOG_FIELDS,
    build_item_id,
    connect_db,
    ensure_schema,
    fetch_catalog_rows,
    infer_year,
    read_csv_rows,
    upsert_catalog_rows,
    write_csv_rows,
)
from generate_queries import DEFAULT_EXCLUDE_TERMS, build_query


def build_catalog_row(
    card: dict[str, str],
    *,
    category: str,
    sport_or_game: str,
    year: str,
    brand: str,
    set_text: str,
    exclude_terms: list[str],
    source_checklist: str,
) -> dict[str, str]:
    set_name = (card.get("set_name") or "").strip()
    player = (card.get("player") or "").strip()
    card_no = (card.get("card_no") or "").strip()
    query_text = build_query(card, year_text=year, set_text=set_text, exclude_terms=exclude_terms)
    item_id = build_item_id(
        category=category,
        sport_or_game=sport_or_game,
        year=year,
        brand=brand,
        set_name=set_name,
        subject_name=player,
        card_no=card_no,
    )
    return {
        "item_id": item_id,
        "category": category,
        "sport_or_game": sport_or_game,
        "year": year,
        "brand": brand,
        "set_name": set_name,
        "subset": (card.get("sheet_name") or "").strip(),
        "subject_name": player,
        "card_no": card_no,
        "team_or_franchise": (card.get("team") or "").strip(),
        "query_text": query_text,
        "query_variant": "default",
        "enabled": "1",
        "source_checklist": source_checklist,
        "notes": "",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Sync checklist-derived cards into a master tracking catalog")
    parser.add_argument("--cards", required=True, help="Input cards CSV from extract_checklist.py")
    parser.add_argument("--db", required=True, help="SQLite database path for catalog/state")
    parser.add_argument("--catalog", default="", help="Optional catalog CSV export path")
    parser.add_argument("--category", default="sports", help="Catalog category, e.g. sports or tcg")
    parser.add_argument("--sport-or-game", default="nba", help="Sport or game name, e.g. nba or pokemon")
    parser.add_argument("--year", default="", help="Year text for item identity and query generation")
    parser.add_argument("--brand", default="Topps", help="Brand text for item identity")
    parser.add_argument("--set-text", default="topps chrome", help="Set text used when generating query_text")
    parser.add_argument(
        "--exclude-terms",
        default=",".join(DEFAULT_EXCLUDE_TERMS),
        help="Comma-separated negative query terms for catalog query_text",
    )
    parser.add_argument("--source-checklist", default="", help="Optional source checklist filename or label")
    args = parser.parse_args()

    cards_path = Path(args.cards)
    cards = read_csv_rows(cards_path)

    source_checklist = args.source_checklist.strip() or cards_path.name
    inferred_year = args.year.strip() or infer_year(source_checklist) or infer_year(args.set_text) or ""
    exclude_terms = [term.strip() for term in args.exclude_terms.split(",") if term.strip()]

    out_rows: list[dict[str, str]] = []
    for card in cards:
        row = build_catalog_row(
            card,
            category=args.category.strip(),
            sport_or_game=args.sport_or_game.strip(),
            year=inferred_year,
            brand=args.brand.strip(),
            set_text=args.set_text.strip(),
            exclude_terms=exclude_terms,
            source_checklist=source_checklist,
        )
        out_rows.append(row)

    db_path = Path(args.db)
    conn = connect_db(db_path)
    ensure_schema(conn)
    inserted, updated = upsert_catalog_rows(conn, out_rows)
    catalog_rows = fetch_catalog_rows(conn, enabled_only=False)
    if args.catalog:
        write_csv_rows(Path(args.catalog), CATALOG_FIELDS, catalog_rows)
    print(f"catalog_rows={len(catalog_rows)} inserted={inserted} updated={updated} db={db_path}")


if __name__ == "__main__":
    main()
