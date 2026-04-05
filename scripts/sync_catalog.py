#!/usr/bin/env python3
from __future__ import annotations

import argparse
from pathlib import Path

from catalog_tools import (
    CATALOG_FIELDS,
    build_item_id,
    infer_year,
    read_csv_rows,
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
    parser.add_argument("--catalog", required=True, help="Catalog CSV to create or update")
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
    catalog_path = Path(args.catalog)
    cards = read_csv_rows(cards_path)
    existing_rows = read_csv_rows(catalog_path)
    existing_by_id = {row.get("item_id", "").strip(): row for row in existing_rows if row.get("item_id", "").strip()}

    source_checklist = args.source_checklist.strip() or cards_path.name
    inferred_year = args.year.strip() or infer_year(source_checklist) or infer_year(args.set_text) or ""
    exclude_terms = [term.strip() for term in args.exclude_terms.split(",") if term.strip()]

    inserted = 0
    updated = 0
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
        item_id = row["item_id"]
        if item_id in existing_by_id:
            merged = dict(existing_by_id[item_id])
            preserved_enabled = merged.get("enabled", "").strip() or "1"
            preserved_notes = merged.get("notes", "")
            merged.update(row)
            merged["enabled"] = preserved_enabled
            merged["notes"] = preserved_notes
            existing_by_id[item_id] = merged
            updated += 1
        else:
            existing_by_id[item_id] = row
            inserted += 1

    out_rows = sorted(existing_by_id.values(), key=lambda row: row.get("item_id", ""))
    write_csv_rows(catalog_path, CATALOG_FIELDS, out_rows)
    print(f"catalog_rows={len(out_rows)} inserted={inserted} updated={updated} -> {catalog_path}")


if __name__ == "__main__":
    main()
