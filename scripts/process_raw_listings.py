#!/usr/bin/env python3
from __future__ import annotations

import argparse
import csv
import html
import re
from datetime import datetime, timezone
from pathlib import Path

from catalog_tools import connect_db, ensure_schema, read_csv_rows, replace_processed_tables

SERIAL_RE = re.compile(r"(?<!\d)(\d{1,4})\s*/\s*(\d{1,5})(?!\d)")
DEFAULT_EXCLUDE_PHRASES = [
    "u pick",
    "u-pick",
    "pick",
    "pick your card",
    "pick from list",
    "you pick",
    "you choose",
    "choose",
    "choose your",
    "qty",
    "singles",
    "pyc",
    "complete your set",
    "complete your sets",
    "updated ",
    "all cards",
    "from list",
    "buy more save more",
    "base singles",
    "singles base",
    "chaser",
    "chasers",
    "chase card",
]
PARALLEL_PATTERNS: list[tuple[str, str, str]] = [
    ("first day issue tri-color", "First Day Issue Tri-Color Refractor", "numbered"),
    ("first day issue silver", "First Day Issue Silver Refractor", "numbered"),
    ("white geometric", "White Geometric Refractor", "numbered"),
    ("red geometric", "Red Geometric Refractor", "numbered"),
    ("black geometric", "Black Geometric Refractor", "numbered"),
    ("orange geometric", "Orange Geometric Refractor", "numbered"),
    ("gold geometric", "Gold Geometric Refractor", "numbered"),
    ("red basketball", "Red Basketball Refractor", "numbered"),
    ("black basketball", "Black Basketball Refractor", "numbered"),
    ("orange basketball", "Orange Basketball Refractor", "numbered"),
    ("gold basketball", "Gold Basketball Refractor", "numbered"),
    ("purple basketball", "Purple Basketball Refractor", "numbered"),
    ("green basketball", "Green Basketball Refractor", "numbered"),
    ("blue basketball", "Blue Basketball Refractor", "numbered"),
    ("aqua basketball", "Aqua Basketball Refractor", "numbered"),
    ("yellow basketball", "Yellow Basketball Refractor", "numbered"),
    ("red raywave", "Red RayWave Refractor", "numbered"),
    ("black raywave", "Black RayWave Refractor", "numbered"),
    ("orange raywave", "Orange RayWave Refractor", "numbered"),
    ("gold raywave", "Gold RayWave Refractor", "numbered"),
    ("purple raywave", "Purple RayWave Refractor", "numbered"),
    ("green raywave", "Green RayWave Refractor", "numbered"),
    ("blue raywave", "Blue RayWave Refractor", "numbered"),
    ("aqua raywave", "Aqua RayWave Refractor", "numbered"),
    ("yellow raywave", "Yellow RayWave Refractor", "numbered"),
    ("red wave", "Red Wave Refractor", "numbered"),
    ("black wave", "Black Wave Refractor", "numbered"),
    ("orange wave", "Orange Wave Refractor", "numbered"),
    ("gold wave", "Gold Wave Refractor", "numbered"),
    ("purple wave", "Purple Wave Refractor", "numbered"),
    ("green wave", "Green Wave Refractor", "numbered"),
    ("blue wave", "Blue Wave Refractor", "numbered"),
    ("red pulsar", "Red Pulsar Refractor", "numbered"),
    ("black pulsar", "Black Pulsar Refractor", "numbered"),
    ("orange pulsar", "Orange Pulsar Refractor", "numbered"),
    ("gold pulsar", "Gold Pulsar Refractor", "numbered"),
    ("purple pulsar", "Purple Pulsar Refractor", "numbered"),
    ("superfractor", "Superfractor", "numbered"),
    ("frozenfractor", "Frozenfractor", "numbered"),
    ("magenta", "Magenta Refractor", "numbered"),
    ("teal", "Teal Refractor", "numbered"),
    ("yellow", "Yellow Refractor", "numbered"),
    ("aqua", "Aqua Refractor", "numbered"),
    ("blue", "Blue Refractor", "numbered"),
    ("green", "Green Refractor", "numbered"),
    ("purple", "Purple Refractor", "numbered"),
    ("gold", "Gold Refractor", "numbered"),
    ("orange", "Orange Refractor", "numbered"),
    ("black", "Black Refractor", "numbered"),
    ("red", "Red Refractor", "numbered"),
    ("raywave", "RayWave Refractor", "unnumbered"),
    ("pulsar", "Pulsar Refractor", "unnumbered"),
    ("skylight", "Skylight Refractor", "unnumbered"),
    ("negative", "Negative Refractor", "unnumbered"),
    ("prism", "Prism Refractor", "unnumbered"),
    ("x-fractor", "X-Fractor", "unnumbered"),
    ("xfractor", "X-Fractor", "unnumbered"),
    ("wave", "Wave Refractor", "unnumbered"),
    ("basketball refractor", "Basketball Refractor", "unnumbered"),
    ("refractor", "Refractor", "unnumbered"),
]
PARALLEL_DENOM_MAP = {
    "Magenta Refractor": "399",
    "Teal Refractor": "299",
    "Yellow Refractor": "275",
    "Yellow Basketball Refractor": "275",
    "Yellow RayWave Refractor": "275",
    "Aqua Refractor": "199",
    "Aqua Basketball Refractor": "199",
    "Aqua RayWave Refractor": "199",
    "Blue Refractor": "150",
    "Blue Basketball Refractor": "150",
    "Blue RayWave Refractor": "150",
    "Blue Wave Refractor": "150",
    "Green Refractor": "99",
    "Green Basketball Refractor": "99",
    "Green RayWave Refractor": "99",
    "Green Wave Refractor": "99",
    "Purple Refractor": "75",
    "Purple Basketball Refractor": "75",
    "Purple Pulsar Refractor": "75",
    "Purple RayWave Refractor": "75",
    "Purple Wave Refractor": "75",
    "Gold Refractor": "50",
    "Gold Basketball Refractor": "50",
    "Gold Geometric Refractor": "50",
    "Gold Pulsar Refractor": "50",
    "Gold RayWave Refractor": "50",
    "Gold Wave Refractor": "50",
    "Orange Refractor": "25",
    "Orange Basketball Refractor": "25",
    "Orange Geometric Refractor": "25",
    "Orange Pulsar Refractor": "25",
    "Orange RayWave Refractor": "25",
    "Orange Wave Refractor": "25",
    "First Day Issue Silver Refractor": "12",
    "Black Refractor": "10",
    "Black Basketball Refractor": "10",
    "Black Geometric Refractor": "10",
    "Black Pulsar Refractor": "10",
    "Black RayWave Refractor": "10",
    "Black Wave Refractor": "10",
    "First Day Issue Tri-Color Refractor": "8",
    "Frozenfractor": "5",
    "Red Refractor": "5",
    "Red Basketball Refractor": "5",
    "Red Geometric Refractor": "5",
    "Red Pulsar Refractor": "5",
    "Red RayWave Refractor": "5",
    "Red Wave Refractor": "5",
    "White Geometric Refractor": "2",
    "Superfractor": "1",
}


def load_rows(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def load_rows_from_db(db_path: Path) -> list[dict[str, str]]:
    conn = connect_db(db_path)
    ensure_schema(conn)
    rows = conn.execute(
        """
        SELECT source, query_id, query_text, query_variant, card_key, card_no, player, set_name, page,
               position_on_page, title, listing_id, sold_date, price, shipping, item_location, listing_type, bid_count,
               scraped_at_utc, url
        FROM raw_listings
        ORDER BY sold_date DESC, scraped_at_utc DESC
        """
    ).fetchall()
    return [{key: ("" if row[key] is None else str(row[key])) for key in row.keys()} for row in rows]


def clean_text(value: str) -> str:
    value = html.unescape(value or "")
    value = re.sub(r"\s+", " ", value)
    return value.strip()


def parse_float(value: str) -> float | None:
    text = (value or "").strip().replace("$", "").replace(",", "")
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def should_skip_title(
    title: str,
    exclude_graded: bool,
    exclude_lots: bool,
    exclude_phrases: list[str],
) -> bool:
    t = f" {title.lower()} "
    if exclude_graded and any(x in t for x in [" psa ", " bgs ", " sgc ", " cgc ", " hga ", " beckett "]):
        return True
    if exclude_lots and (
        re.search(r"\blots?\b", t)
        or re.search(r"\bteam set\b", t)
        or re.search(r"\bbreak\b", t)
        or re.search(r"\bcase break\b", t)
        or re.search(r"\bmystery pack\b", t)
        or re.search(r"\b\d+\s*card\s*lot\b", t)
        or re.search(r"^\s*\(?\d+\)?\s*x?\s*(card|cards)\b", t)
    ):
        return True
    return any(phrase in t for phrase in exclude_phrases if phrase)


def title_matches_card(title: str, player: str, card_no: str, require_player: bool, require_cardno: bool) -> tuple[bool, bool]:
    t = title.lower()
    player = player.lower().strip()
    card_no = card_no.lower().strip()

    matches_player = True
    if require_player and player:
        parts = [p for p in re.split(r"[\s\-.]+", player) if p]
        last = parts[-1] if parts else ""
        matches_player = player in t or bool(last and last in t)

    matches_card_no = True
    if require_cardno and card_no:
        matches_card_no = re.search(rf"(?<![0-9]){re.escape(card_no)}(?![0-9])", t) is not None

    return matches_player, matches_card_no


def extract_serial_pair(text: str) -> tuple[str, str]:
    for match in SERIAL_RE.finditer(text or ""):
        left = match.group(1).replace(",", "")
        right = match.group(2).replace(",", "")
        try:
            n = int(left)
            d = int(right)
        except ValueError:
            continue
        if d > 0 and n <= d:
            return left, right
    return "", ""


def detect_parallel(title: str) -> tuple[str, str, str, str]:
    t = f" {title.lower()} "
    serial_no, serial_denom = extract_serial_pair(title)
    for needle, parallel_name, parallel_class in PARALLEL_PATTERNS:
        if f" {needle} " in t:
            if not serial_denom:
                serial_denom = PARALLEL_DENOM_MAP.get(parallel_name, "")
            return parallel_name, parallel_class, serial_no, serial_denom
    if serial_denom:
        return "Unknown Numbered Parallel", "numbered", serial_no, serial_denom
    return "Base", "base", "", ""


def dedupe_key(row: dict[str, str]) -> tuple[str, str, str, str, str]:
    listing_id = (row.get("listing_id") or "").strip()
    if listing_id:
        return ("listing_id", listing_id, "", "", "")
    return (
        "fallback",
        (row.get("card_key") or "").strip().lower(),
        (row.get("title") or "").strip().lower(),
        (row.get("sold_date") or "").strip(),
        (row.get("price") or "").strip(),
    )


def write_csv(path: Path, rows: list[dict[str, str]], fieldnames: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description="Filter and classify raw scraped listing rows")
    parser.add_argument("--input", default="", help="Raw listings CSV from scrape_ebay_sold.py")
    parser.add_argument("--db", default="", help="Optional SQLite database path for raw/processed storage")
    parser.add_argument("--output", default="", help="Optional output cleaned comps CSV")
    parser.add_argument("--rejects-output", default="", help="Optional CSV for rejected rows")
    parser.add_argument("--exclude-graded", action="store_true", default=True)
    parser.add_argument("--exclude-lots", action="store_true", default=True)
    parser.add_argument("--include-graded", action="store_true", help="Include graded listings")
    parser.add_argument("--include-lots", action="store_true", help="Include lot/break/multi-card listings")
    parser.add_argument(
        "--exclude-phrases",
        default=",".join(DEFAULT_EXCLUDE_PHRASES),
        help="Comma-separated title phrases to exclude",
    )
    parser.add_argument("--no-require-player-in-title", action="store_true", help="Allow titles without player name")
    parser.add_argument("--require-cardno-in-title", action="store_true", help="Require card number in title")
    parser.add_argument(
        "--listing-mode",
        choices=["both", "auction_only", "fixed_only"],
        default="both",
        help="Filter final output by listing type",
    )
    args = parser.parse_args()

    if args.include_graded:
        args.exclude_graded = False
    if args.include_lots:
        args.exclude_lots = False

    exclude_phrases = [f" {part.strip().lower()} " for part in args.exclude_phrases.split(",") if part.strip()]
    if args.db.strip():
        input_rows = load_rows_from_db(Path(args.db))
    elif args.input.strip():
        input_rows = load_rows(Path(args.input))
    else:
        raise SystemExit("pass either --input or --db")
    kept: list[dict[str, str]] = []
    rejects: list[dict[str, str]] = []
    seen = set()

    for row in input_rows:
        title = clean_text(row.get("title", ""))
        listing_type = (row.get("listing_type") or "").strip()
        reject_reason = ""

        if should_skip_title(title, args.exclude_graded, args.exclude_lots, exclude_phrases):
            reject_reason = "title_filter"
        else:
            matches_player, matches_cardno = title_matches_card(
                title=title,
                player=row.get("player", ""),
                card_no=row.get("card_no", ""),
                require_player=(not args.no_require_player_in_title),
                require_cardno=args.require_cardno_in_title,
            )
            if not matches_player:
                reject_reason = "player_mismatch"
            elif not matches_cardno:
                reject_reason = "cardno_mismatch"
            elif args.listing_mode == "auction_only" and listing_type == "fixed_price":
                reject_reason = "listing_mode"
            elif args.listing_mode == "fixed_only" and listing_type == "auction":
                reject_reason = "listing_mode"
            else:
                key = dedupe_key(row)
                if key in seen:
                    reject_reason = "dedupe"
                else:
                    seen.add(key)
                    parallel, parallel_class, serial_no, serial_denom = detect_parallel(title)
                    shipping = parse_float(row.get("shipping", ""))
                    price = parse_float(row.get("price", ""))
                    kept.append(
                        {
                            "source": "ebay_processed",
                            "query_id": row.get("query_id", ""),
                            "query_text": row.get("query_text", ""),
                            "query_variant": row.get("query_variant", ""),
                            "card_key": row.get("card_key", ""),
                            "card_no": row.get("card_no", ""),
                            "player": row.get("player", ""),
                            "set_name": row.get("set_name", ""),
                            "title": title,
                            "listing_id": row.get("listing_id", ""),
                            "sold_date": row.get("sold_date", ""),
                            "price": row.get("price", ""),
                            "shipping": row.get("shipping", ""),
                            "item_location": row.get("item_location", ""),
                            "total_price": f"{(price or 0.0) + (shipping or 0.0):.2f}" if price is not None else "",
                            "listing_type": listing_type,
                            "is_auction": "1" if listing_type == "auction" else "0",
                            "bid_count": row.get("bid_count", ""),
                            "parallel": parallel,
                            "parallel_class": parallel_class,
                            "serial_no": serial_no,
                            "serial_denom": serial_denom,
                            "scraped_at_utc": row.get("scraped_at_utc", ""),
                            "url": row.get("url", ""),
                        }
                    )
                    continue

        reject_row = dict(row)
        reject_row["reject_reason"] = reject_reason
        rejects.append(reject_row)

    keep_fields = [
        "source",
        "query_id",
        "query_text",
        "query_variant",
        "card_key",
        "card_no",
        "player",
        "set_name",
        "title",
        "listing_id",
        "sold_date",
        "price",
        "shipping",
        "item_location",
        "total_price",
        "listing_type",
        "is_auction",
        "bid_count",
        "parallel",
        "parallel_class",
        "serial_no",
        "serial_denom",
        "scraped_at_utc",
        "url",
    ]
    if args.output:
        write_csv(Path(args.output), kept, keep_fields)

    if args.rejects_output:
        reject_fields = list(input_rows[0].keys()) + ["reject_reason"] if input_rows else ["reject_reason"]
        write_csv(Path(args.rejects_output), rejects, reject_fields)

    if args.db.strip():
        conn = connect_db(Path(args.db))
        ensure_schema(conn)
        replace_processed_tables(
            conn,
            kept_rows=kept,
            rejected_rows=rejects,
            processed_at_utc=datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        )

    if args.output:
        print(f"wrote {len(kept)} cleaned rows -> {args.output}")
    elif args.db.strip():
        print(f"wrote {len(kept)} cleaned rows -> {args.db}")
    if args.rejects_output:
        print(f"wrote {len(rejects)} rejected rows -> {args.rejects_output}")


if __name__ == "__main__":
    main()
