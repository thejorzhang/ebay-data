#!/usr/bin/env python3
import argparse
import csv
import json
import os
import time
import urllib.parse
import urllib.request
from pathlib import Path


def load_cards(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def build_query(card: dict[str, str], year_prefix: str) -> str:
    return f"{year_prefix} Topps Chrome Basketball {card['card_no']} {card['player']}"


def fetch_sold_items(token: str, query: str, limit: int = 25) -> list[dict]:
    base_url = "https://api.ebay.com/buy/browse/v1/item_summary/search"
    params = {
        "q": query,
        "limit": str(limit),
        "filter": "soldItems:{true}",
    }
    url = f"{base_url}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "X-EBAY-C-MARKETPLACE-ID": "EBAY_US",
        },
        method="GET",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    return payload.get("itemSummaries", [])


def to_comp_rows(card: dict[str, str], items: list[dict], source: str = "ebay") -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for item in items:
        price = (item.get("price") or {}).get("value")
        shipping = ((item.get("shippingOptions") or [{}])[0].get("shippingCost") or {}).get("value")
        out.append(
            {
                "source": source,
                "card_key": card["card_key"],
                "card_no": card["card_no"],
                "player": card["player"],
                "set_name": card["set_name"],
                "title": item.get("title", ""),
                "listing_id": item.get("itemId", ""),
                "sold_date": item.get("itemEndDate", ""),
                "price": str(price or ""),
                "shipping": str(shipping or ""),
                "url": item.get("itemWebUrl", ""),
            }
        )
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description="Fetch sold comps from eBay Browse API")
    parser.add_argument("--cards", required=True, help="Input cards CSV")
    parser.add_argument("--output", required=True, help="Output comps CSV")
    parser.add_argument("--limit-cards", type=int, default=100, help="Number of cards to query")
    parser.add_argument("--items-per-card", type=int, default=20, help="Max sold items returned per card")
    parser.add_argument("--delay-seconds", type=float, default=0.3, help="Delay between requests")
    parser.add_argument("--year-prefix", default="2025-26", help="Year text in search query")
    args = parser.parse_args()

    token = os.getenv("EBAY_BROWSE_TOKEN", "").strip()
    if not token:
        raise SystemExit("Set EBAY_BROWSE_TOKEN before running this script.")

    cards = load_cards(Path(args.cards))[: args.limit_cards]
    rows: list[dict[str, str]] = []

    for i, card in enumerate(cards, start=1):
        query = build_query(card, args.year_prefix)
        try:
            items = fetch_sold_items(token=token, query=query, limit=args.items_per_card)
            rows.extend(to_comp_rows(card, items))
            print(f"[{i}/{len(cards)}] {card['card_key']} -> {len(items)} items")
        except Exception as exc:  # noqa: BLE001
            print(f"[{i}/{len(cards)}] ERROR {card['card_key']}: {exc}")
        time.sleep(args.delay_seconds)

    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "source",
        "card_key",
        "card_no",
        "player",
        "set_name",
        "title",
        "listing_id",
        "sold_date",
        "price",
        "shipping",
        "url",
    ]
    with output_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    print(f"wrote {len(rows)} comps -> {output_path}")


if __name__ == "__main__":
    main()
