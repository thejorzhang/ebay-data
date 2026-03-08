#!/usr/bin/env python3
import argparse
import concurrent.futures
import csv
import html
import http.client
import os
import random
import re
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone, date
from pathlib import Path
from typing import Optional


MONEY_RE = re.compile(r"(?:US\s*)?\$\s*([0-9,]+(?:\.[0-9]{2})?)", re.IGNORECASE)
ITEM_BLOCK_RE = re.compile(r'<li[^>]*\bid=item[0-9a-f]+[^>]*\bclass="[^"]*s-card[^"]*"', re.IGNORECASE)
SERIAL_RE = re.compile(r"(?<!\d)(\d{1,4})\s*/\s*(\d{1,5})(?!\d)")

# Parallel names sourced from the official Topps odds sheet.
# Order matters: more specific patterns should come first.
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
DEFAULT_EXCLUDE_PHRASES = [
    "u pick",
    "u-pick",
    "pick your card",
    "pick from list",
    "you pick",
    "you choose",
    "choose your",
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


def clean_text(value: str) -> str:
    value = re.sub(r"<[^>]+>", " ", value)
    value = html.unescape(value)
    value = re.sub(r"\s+", " ", value)
    return value.strip()


def extract_first(pattern: str, text: str) -> str:
    m = re.search(pattern, text, flags=re.IGNORECASE)
    return m.group(1).strip() if m else ""


def parse_money(value: str) -> str:
    m = MONEY_RE.search(value or "")
    return m.group(1).replace(",", "") if m else ""


def parse_bid_count(value: str) -> str:
    m = re.search(r"([0-9][0-9,]*)\s+bids?", value or "", flags=re.IGNORECASE)
    return m.group(1).replace(",", "") if m else ""


def extract_serial_pair(text: str) -> tuple[str, str]:
    for m in SERIAL_RE.finditer(text or ""):
        left = m.group(1).replace(",", "")
        right = m.group(2).replace(",", "")
        try:
            n = int(left)
            d = int(right)
        except ValueError:
            continue
        if d <= 0:
            continue
        # Valid card serials are generally n <= d; this avoids year fragments like 2025/26.
        if n <= d:
            return left, right
    return "", ""


def detect_parallel(title: str) -> tuple[str, str, str, str]:
    t = f" {title.lower()} "
    serial_no, serial_denom = extract_serial_pair(title or "")

    for needle, parallel_name, parallel_class in PARALLEL_PATTERNS:
        if f" {needle} " in t:
            if serial_denom == "":
                serial_denom = PARALLEL_DENOM_MAP.get(parallel_name, "")
            return parallel_name, parallel_class, serial_no, serial_denom

    if serial_denom:
        return "Unknown Numbered Parallel", "numbered", serial_no, serial_denom
    return "Base", "base", "", ""


def listing_id_from_url(url: str) -> str:
    patterns = [
        r"/itm/(?:[^/]+/)?(\d{9,15})",
        r"/(\d{9,15})(?:\?|$)",
    ]
    for pat in patterns:
        m = re.search(pat, url)
        if m:
            return m.group(1)
    return ""


def canonical_item_url(url: str) -> str:
    listing_id = listing_id_from_url(url)
    if listing_id:
        return f"https://www.ebay.com/itm/{listing_id}"
    return url


def listing_format(block_text: str) -> str:
    t = block_text.lower()
    if " bid" in t or " bids" in t or "auction" in t:
        return "auction"
    if "buy it now" in t:
        return "fixed_price"
    return "unknown"


def should_skip_title(
    title: str,
    exclude_graded: bool,
    exclude_lots: bool,
    exclude_phrases: list[str],
) -> bool:
    t = title.lower()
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
    for phrase in exclude_phrases:
        if phrase and phrase in t:
            return True
    return False


def title_matches_card(card: dict[str, str], title: str, require_player: bool, require_cardno: bool) -> bool:
    t = title.lower()
    player = (card.get("player") or "").lower().strip()
    card_no = (card.get("card_no") or "").lower().strip()

    if require_player and player:
        parts = [p for p in re.split(r"[\s\-.]+", player) if p]
        last = parts[-1] if parts else ""
        has_player = player in t or (last and last in t)
        if not has_player:
            return False

    if require_cardno and card_no:
        # Avoid matching card #1 to year strings like 2025.
        has_card_no = re.search(rf"(?<![0-9]){re.escape(card_no)}(?![0-9])", t) is not None
        if not has_card_no:
            return False

    return True


def build_query(card: dict[str, str], year_prefix: str) -> str:
    return f"{year_prefix} Topps Chrome Basketball {card['card_no']} {card['player']}"


def build_query_without_card_no(card: dict[str, str], year_prefix: str) -> str:
    return f"{year_prefix} Topps Chrome Basketball {card['player']}"


def build_query_without_year(card: dict[str, str]) -> str:
    return f"Topps Chrome Basketball {card['card_no']} {card['player']}"


def build_url(query: str, page: int, auction_only: bool, fixed_only: bool) -> str:
    params = {
        "_nkw": query,
        "LH_Sold": "1",
        "LH_Complete": "1",
        "_pgn": str(page),
        "_ipg": "240",
    }
    if auction_only:
        params["LH_Auction"] = "1"
    if fixed_only:
        params["LH_BIN"] = "1"
    return "https://www.ebay.com/sch/i.html?" + urllib.parse.urlencode(params)


def fetch_html(
    url: str,
    ssl_context: ssl.SSLContext,
    timeout_seconds: int = 30,
    retries: int = 2,
    retry_backoff_seconds: float = 1.0,
    retry_jitter_seconds: float = 0.4,
) -> str:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36"
            )
        },
        method="GET",
    )
    attempts = max(1, retries + 1)
    for attempt in range(1, attempts + 1):
        try:
            with urllib.request.urlopen(req, timeout=timeout_seconds, context=ssl_context) as resp:
                return resp.read().decode("utf-8", errors="ignore")
        except (
            TimeoutError,
            urllib.error.URLError,
            http.client.IncompleteRead,
            ConnectionResetError,
        ):
            if attempt >= attempts:
                raise
            sleep_s = (retry_backoff_seconds * attempt) + (random.random() * max(0.0, retry_jitter_seconds))
            if sleep_s > 0:
                time.sleep(sleep_s)
    raise RuntimeError("unreachable fetch_html retry loop")


def parse_items_from_html(page_html: str) -> list[dict[str, str]]:
    starts = [m.start() for m in ITEM_BLOCK_RE.finditer(page_html)]
    blocks: list[str] = []
    for idx, start in enumerate(starts):
        end = starts[idx + 1] if idx + 1 < len(starts) else page_html.find("</ul>", start)
        if end == -1:
            end = len(page_html)
        blocks.append(page_html[start:end])

    rows: list[dict[str, str]] = []
    for block in blocks:
        link = extract_first(r'class="(?:s-item__link|s-card__link)[^"]*"\s+href=([^\s>]+)', block)
        if not link:
            link = extract_first(r'class="(?:s-item__link|s-card__link)[^"]*"\s+href="([^"]+)"', block)

        title_html = extract_first(r'class="s-card__title[^"]*">([\s\S]*?)</div>', block)
        if not title_html:
            title_html = extract_first(r'class="s-item__title[^"]*">([\s\S]*?)</h3>', block)
        if not title_html:
            title_html = extract_first(r'class="s-item__title[^"]*">([\s\S]*?)</span>', block)
        if not title_html:
            title_html = extract_first(r'alt="([^"]+)"', block)
        title = clean_text(title_html).replace("New Listing", "").strip()
        if not link or not title or title.lower() in {"shop on ebay", "new listing"}:
            continue

        price_html = extract_first(r'class="[^"]*(?:s-item__price|s-card__price)[^"]*">([\s\S]*?)</span>', block)
        shipping_html = extract_first(
            r'class="[^"]*(?:s-item__shipping|su-styled-text secondary large)[^"]*">([\s\S]*?)</span>',
            block,
        )
        sold_caption_html = extract_first(r'(?:s-item__caption--signal|aria-label="Sold Item")[^>]*>([\s\S]*?)</span>', block)

        sold_caption = clean_text(sold_caption_html)
        sold_date = extract_first(r"Sold\s+([A-Za-z]{3}\s+\d{1,2},\s+\d{4})", sold_caption)

        parallel_name, parallel_class, serial_no, serial_denom = detect_parallel(title)
        rows.append(
            {
                "title": title,
                "url": canonical_item_url(html.unescape(link)),
                "listing_id": listing_id_from_url(link),
                "price": parse_money(clean_text(price_html)),
                "shipping": parse_money(clean_text(shipping_html)),
                "sold_date": sold_date,
                "listing_format": listing_format(clean_text(block)),
                "bid_count": parse_bid_count(clean_text(block)),
                "parallel": parallel_name,
                "parallel_class": parallel_class,
                "serial_no": serial_no,
                "serial_denom": serial_denom,
            }
        )
    return rows


def load_cards(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def read_csv_rows(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def parse_sold_date(value: str) -> Optional[date]:
    text = (value or "").strip()
    if not text:
        return None
    for fmt in ("%b %d, %Y", "%Y-%m-%d", "%m/%d/%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def scan_existing_output(path: Path, need_seen: bool) -> tuple[int, set[tuple[str, str, str, str, str]], Optional[date]]:
    if not path.exists():
        return 0, set(), None

    count = 0
    seen: set[tuple[str, str, str, str, str]] = set()
    latest: Optional[date] = None
    with path.open("r", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            count += 1
            if need_seen:
                seen.add(dedupe_key(row))
            sold = parse_sold_date(row.get("sold_date", ""))
            if sold and (latest is None or sold > latest):
                latest = sold
    return count, seen, latest


def append_csv_rows(path: Path, fieldnames: list[str], rows: list[dict[str, str]]) -> None:
    if not rows:
        return
    write_header = not path.exists() or os.path.getsize(path) == 0
    with path.open("a", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        if write_header:
            writer.writeheader()
        writer.writerows(rows)


def overwrite_csv_rows(path: Path, fieldnames: list[str], rows: list[dict[str, str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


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


def main() -> None:
    parser = argparse.ArgumentParser(description="Scrape sold eBay listings from search pages")
    parser.add_argument("--cards", required=True, help="cards.csv")
    parser.add_argument("--output", required=True, help="Output comps CSV")
    parser.add_argument(
        "--run-log",
        default="data/processed/scrape_run_log.csv",
        help="CSV log file for run-level metadata and quality flags.",
    )
    parser.add_argument(
        "--append-existing",
        action="store_true",
        help="Append only unseen rows into existing output file (dedupe by listing_id/fallback key).",
    )
    parser.add_argument("--limit-cards", type=int, default=100)
    parser.add_argument("--max-pages", type=int, default=1)
    parser.add_argument(
        "--stop-on-empty-pages",
        type=int,
        default=2,
        help="Stop paging a query after this many consecutive empty parsed pages. Use 0 to disable.",
    )
    parser.add_argument(
        "--stop-on-no-kept-pages",
        type=int,
        default=3,
        help=(
            "Stop paging a query after this many consecutive pages that produce 0 kept rows "
            "after filters/matching. Use 0 to disable."
        ),
    )
    parser.add_argument("--delay-seconds", type=float, default=1.0)
    parser.add_argument(
        "--request-jitter-seconds",
        type=float,
        default=0.35,
        help="Randomized extra sleep [0, jitter] after each page fetch.",
    )
    parser.add_argument("--request-timeout-seconds", type=int, default=30, help="HTTP timeout per page request.")
    parser.add_argument("--request-retries", type=int, default=2, help="Retries per page request on transient network errors.")
    parser.add_argument(
        "--request-retry-backoff-seconds",
        type=float,
        default=1.0,
        help="Linear retry backoff base (attempt multiplier).",
    )
    parser.add_argument(
        "--request-retry-jitter-seconds",
        type=float,
        default=0.4,
        help="Random retry jitter range [0, jitter].",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=1,
        help="Concurrent card workers. Keep small (e.g. 2-5) to reduce blocking risk.",
    )
    parser.add_argument(
        "--checkpoint-every-cards",
        type=int,
        default=0,
        help="Write partial output every N cards. 0 disables checkpoints.",
    )
    parser.add_argument("--year-prefix", default="2025-26")
    parser.add_argument(
        "--listing-mode",
        choices=["both", "auction_only", "fixed_only"],
        default="both",
        help="Which sold listing types to retain",
    )
    parser.add_argument("--exclude-graded", action="store_true", default=True)
    parser.add_argument("--exclude-lots", action="store_true", default=True)
    parser.add_argument(
        "--include-graded",
        action="store_true",
        help="Include graded listings (PSA/BGS/SGC/CGC/HGA). Overrides --exclude-graded.",
    )
    parser.add_argument(
        "--include-lots",
        action="store_true",
        help="Include lot/break/multi-card style listings. Overrides --exclude-lots.",
    )
    parser.add_argument(
        "--exclude-phrases",
        default=",".join(DEFAULT_EXCLUDE_PHRASES),
        help="Comma-separated title phrases to exclude",
    )
    parser.add_argument(
        "--no-require-player-in-title",
        action="store_true",
        help="Allow titles that do not contain the player name",
    )
    parser.add_argument(
        "--require-cardno-in-title",
        action="store_true",
        help="Require card number text in title (stricter, may drop valid comps)",
    )
    parser.add_argument(
        "--raw-query",
        default="",
        help="Run a single manual query (e.g. 'topps chrome') and ignore --cards.",
    )
    parser.add_argument(
        "--fallback-without-card-no",
        action="store_true",
        default=True,
        help="If strict query returns 0 rows, retry without card number.",
    )
    parser.add_argument(
        "--fallback-without-year",
        action="store_true",
        default=True,
        help="If still 0 rows, retry without year prefix.",
    )
    parser.add_argument(
        "--debug-html-dir",
        default="",
        help="Directory to write first-page HTML per card for parser debugging.",
    )
    parser.add_argument(
        "--ca-bundle",
        default="",
        help="Path to custom CA bundle PEM file (preferred when behind corporate proxy).",
    )
    parser.add_argument(
        "--insecure-skip-tls-verify",
        action="store_true",
        help="Disable TLS certificate verification (temporary fallback only).",
    )
    parser.add_argument(
        "--since-last-sold-date",
        action="store_true",
        help="Only keep listings sold after the latest sold_date in --output.",
    )
    parser.add_argument(
        "--since-date",
        default="",
        help="Optional explicit cutoff date YYYY-MM-DD; only listings newer than this are kept.",
    )
    parser.add_argument(
        "--stop-on-older-pages",
        type=int,
        default=1,
        help="When cutoff is enabled, stop query after N consecutive pages where all parseable dates are older/equal.",
    )
    args = parser.parse_args()
    if args.include_graded:
        args.exclude_graded = False
    if args.include_lots:
        args.exclude_lots = False

    cards = load_cards(Path(args.cards))[: args.limit_cards]
    if args.raw_query.strip():
        cards = [
            {
                "card_key": f"manual|{args.raw_query.strip().lower().replace(' ', '-')}",
                "card_no": "",
                "player": args.raw_query.strip(),
                "set_name": "manual_query",
            }
        ]
    out_rows: list[dict[str, str]] = []
    scraped_at_utc = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run_stats = {
        "run_id": run_id,
        "started_at_utc": scraped_at_utc,
        "cards_attempted": 0,
        "cards_with_rows": 0,
        "zero_row_cards": 0,
        "pages_fetched": 0,
        "page_errors": 0,
        "dns_errors": 0,
        "challenge_like_pages": 0,
        "parsed_items": 0,
        "dropped_title_filters": 0,
        "dropped_card_match": 0,
        "dropped_listing_mode": 0,
        "dropped_old_date": 0,
        "rows_after_filter_before_dedupe": 0,
        "rows_after_dedupe_this_run": 0,
        "new_unique_appended": 0,
        "existing_rows_before_append": 0,
        "rows_written_total": 0,
        "quality_flags": "",
    }

    auction_only = args.listing_mode == "auction_only"
    fixed_only = args.listing_mode == "fixed_only"
    if args.insecure_skip_tls_verify:
        ssl_context = ssl._create_unverified_context()
    elif args.ca_bundle:
        ssl_context = ssl.create_default_context(cafile=args.ca_bundle)
    else:
        ssl_context = ssl.create_default_context()
    exclude_phrases = [x.strip().lower() for x in args.exclude_phrases.split(",") if x.strip()]
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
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

    existing_before = 0
    existing_seen: set[tuple[str, str, str, str, str]] = set()
    latest_existing_sold_date: Optional[date] = None
    if output_path.exists() and (args.append_existing or args.since_last_sold_date):
        existing_before, existing_seen, latest_existing_sold_date = scan_existing_output(
            output_path,
            need_seen=args.append_existing,
        )

    cutoff_date: Optional[date] = None
    if args.since_date.strip():
        parsed = parse_sold_date(args.since_date.strip())
        if parsed is None:
            raise SystemExit(f"invalid --since-date '{args.since_date}'; expected YYYY-MM-DD")
        cutoff_date = parsed
    elif args.since_last_sold_date:
        cutoff_date = latest_existing_sold_date
    if cutoff_date:
        print(f"cutoff_sold_date={cutoff_date.isoformat()} (keeping newer listings only)")

    workers = max(1, int(args.workers))
    if workers > 1:
        print(f"workers={workers}")

    def scrape_one_card(i: int, card: dict[str, str]) -> tuple[int, dict[str, str], list[dict[str, str]], dict[str, int]]:
        local_stats = {
            "pages_fetched": 0,
            "page_errors": 0,
            "dns_errors": 0,
            "challenge_like_pages": 0,
            "parsed_items": 0,
            "dropped_title_filters": 0,
            "dropped_card_match": 0,
            "dropped_listing_mode": 0,
            "dropped_old_date": 0,
            "rows_after_filter_before_dedupe": 0,
        }
        if args.raw_query.strip():
            query_attempts = [args.raw_query.strip()]
        else:
            query_attempts = [build_query(card, args.year_prefix)]
            if args.fallback_without_card_no:
                query_attempts.append(build_query_without_card_no(card, args.year_prefix))
            if args.fallback_without_year:
                query_attempts.append(build_query_without_year(card))

        card_rows: list[dict[str, str]] = []
        for attempt_idx, query in enumerate(query_attempts, start=1):
            attempt_rows: list[dict[str, str]] = []
            consecutive_empty_pages = 0
            consecutive_no_kept_pages = 0
            consecutive_older_pages = 0
            for page in range(1, args.max_pages + 1):
                url = build_url(query=query, page=page, auction_only=auction_only, fixed_only=fixed_only)
                try:
                    local_stats["pages_fetched"] += 1
                    page_html = fetch_html(
                        url,
                        ssl_context=ssl_context,
                        timeout_seconds=args.request_timeout_seconds,
                        retries=args.request_retries,
                        retry_backoff_seconds=args.request_retry_backoff_seconds,
                        retry_jitter_seconds=args.request_retry_jitter_seconds,
                    )
                    items = parse_items_from_html(page_html)
                    local_stats["parsed_items"] += len(items)
                    if len(items) == 0:
                        consecutive_empty_pages += 1
                        low = page_html.lower()
                        if any(x in low for x in ["captcha", "pardon the interruption", "verify", "challenge", "robot"]):
                            local_stats["challenge_like_pages"] += 1
                    else:
                        consecutive_empty_pages = 0
                    if args.debug_html_dir and page == 1:
                        debug_dir = Path(args.debug_html_dir)
                        debug_dir.mkdir(parents=True, exist_ok=True)
                        debug_file = debug_dir / f"{card['card_key'].replace('|', '_')}_attempt{attempt_idx}.html"
                        debug_file.write_text(page_html, encoding="utf-8")
                except Exception as exc:  # noqa: BLE001
                    local_stats["page_errors"] += 1
                    if any(
                        x in str(exc).lower()
                        for x in ["nodename nor servname", "name or service not known", "temporary failure in name resolution"]
                    ):
                        local_stats["dns_errors"] += 1
                    print(f"[{i}/{len(cards)}] page error {card['card_key']} p{page}: {exc}")
                    continue

                if cutoff_date:
                    page_dates = [parse_sold_date(item.get("sold_date", "")) for item in items]
                    page_dates = [d for d in page_dates if d is not None]
                    if page_dates and all(d <= cutoff_date for d in page_dates):
                        consecutive_older_pages += 1
                    else:
                        consecutive_older_pages = 0

                kept_this_page = 0
                for item in items:
                    if should_skip_title(item["title"], args.exclude_graded, args.exclude_lots, exclude_phrases):
                        local_stats["dropped_title_filters"] += 1
                        continue
                    if not title_matches_card(
                        card=card,
                        title=item["title"],
                        require_player=(not args.no_require_player_in_title),
                        require_cardno=args.require_cardno_in_title,
                    ):
                        local_stats["dropped_card_match"] += 1
                        continue
                    if args.listing_mode == "fixed_only" and item["listing_format"] == "auction":
                        local_stats["dropped_listing_mode"] += 1
                        continue
                    if args.listing_mode == "auction_only" and item["listing_format"] == "fixed_price":
                        local_stats["dropped_listing_mode"] += 1
                        continue
                    if cutoff_date:
                        sold = parse_sold_date(item.get("sold_date", ""))
                        if sold and sold <= cutoff_date:
                            local_stats["dropped_old_date"] += 1
                            continue
                    attempt_rows.append(
                        {
                            "source": "ebay_scrape",
                            "card_key": card["card_key"],
                            "card_no": card["card_no"],
                            "player": card["player"],
                            "set_name": card["set_name"],
                            "title": item["title"],
                            "listing_id": item["listing_id"],
                            "sold_date": item["sold_date"],
                            "price": item["price"],
                            "shipping": item["shipping"],
                            "listing_type": item["listing_format"],
                            "is_auction": "1" if item["listing_format"] == "auction" else "0",
                            "bid_count": item["bid_count"] if item["listing_format"] == "auction" else "",
                            "parallel": item["parallel"],
                            "parallel_class": item["parallel_class"],
                            "serial_no": item["serial_no"],
                            "serial_denom": item["serial_denom"],
                            "scraped_at_utc": scraped_at_utc,
                            "url": item["url"],
                        }
                    )
                    kept_this_page += 1

                if kept_this_page == 0:
                    consecutive_no_kept_pages += 1
                else:
                    consecutive_no_kept_pages = 0

                if args.stop_on_empty_pages > 0 and consecutive_empty_pages >= args.stop_on_empty_pages:
                    break
                if args.stop_on_no_kept_pages > 0 and consecutive_no_kept_pages >= args.stop_on_no_kept_pages:
                    break
                if cutoff_date and args.stop_on_older_pages > 0 and consecutive_older_pages >= args.stop_on_older_pages:
                    break

                sleep_s = max(0.0, args.delay_seconds) + random.random() * max(0.0, args.request_jitter_seconds)
                if sleep_s > 0:
                    time.sleep(sleep_s)

            if attempt_rows:
                card_rows = attempt_rows
                break

        local_stats["rows_after_filter_before_dedupe"] = len(card_rows)
        seen = set()
        deduped = []
        for row in card_rows:
            key = (row["listing_id"], row["title"], row["price"])
            if key in seen:
                continue
            seen.add(key)
            deduped.append(row)
        return i, card, deduped, local_stats

    interrupted = False
    processed_cards = 0
    flushed_new_rows = 0
    seen_global = set(existing_seen)

    def process_card_result(i: int, card: dict[str, str], deduped: list[dict[str, str]], local_stats: dict[str, int]) -> None:
        nonlocal processed_cards, flushed_new_rows, out_rows
        processed_cards += 1
        for k, v in local_stats.items():
            run_stats[k] += v

        run_stats["rows_after_dedupe_this_run"] += len(deduped)
        if len(deduped) > 0:
            run_stats["cards_with_rows"] += 1
        else:
            run_stats["zero_row_cards"] += 1

        if args.append_existing:
            for row in deduped:
                key = dedupe_key(row)
                if key in seen_global:
                    continue
                seen_global.add(key)
                out_rows.append(row)
        else:
            out_rows.extend(deduped)

        print(f"[{i}/{len(cards)}] {card['card_key']} -> {len(deduped)} sold rows")
        if args.checkpoint_every_cards > 0 and processed_cards % args.checkpoint_every_cards == 0:
            if args.append_existing and out_rows:
                append_csv_rows(output_path, fieldnames, out_rows)
                flushed_new_rows += len(out_rows)
                out_rows = []
                print(f"checkpoint appended {flushed_new_rows} new rows -> {output_path}")
            elif not args.append_existing:
                overwrite_csv_rows(output_path, fieldnames, out_rows)
                print(f"checkpoint wrote {len(out_rows)} rows -> {output_path}")

    try:
        run_stats["cards_attempted"] = len(cards)
        card_args = list(enumerate(cards, start=1))
        if workers == 1:
            for i, card in card_args:
                res = scrape_one_card(i, card)
                process_card_result(*res)
        else:
            with concurrent.futures.ThreadPoolExecutor(max_workers=workers, thread_name_prefix="scrape") as ex:
                futures = [ex.submit(scrape_one_card, i, card) for i, card in card_args]
                for fut in concurrent.futures.as_completed(futures):
                    res = fut.result()
                    process_card_result(*res)
    except KeyboardInterrupt:
        interrupted = True
        print("keyboard interrupt received; writing partial results")

    if args.append_existing:
        append_csv_rows(output_path, fieldnames, out_rows)
        appended_total = flushed_new_rows + len(out_rows)
        run_stats["existing_rows_before_append"] = existing_before
        run_stats["new_unique_appended"] = appended_total
        run_stats["rows_written_total"] = existing_before + appended_total
        print(
            f"append-existing: existing={existing_before}, new_unique={appended_total}, "
            f"total={run_stats['rows_written_total']}"
        )
    else:
        overwrite_csv_rows(output_path, fieldnames, out_rows)
        run_stats["existing_rows_before_append"] = 0
        run_stats["new_unique_appended"] = len(out_rows)
        run_stats["rows_written_total"] = len(out_rows)
    run_stats["finished_at_utc"] = datetime.now(timezone.utc).replace(microsecond=0).isoformat()

    quality_flags: list[str] = []
    if run_stats["cards_attempted"] > 0:
        zero_rate = run_stats["zero_row_cards"] / run_stats["cards_attempted"]
        if zero_rate >= 0.8:
            quality_flags.append(f"HIGH_ZERO_RATE:{zero_rate:.2f}")
    if run_stats["dns_errors"] > 0:
        quality_flags.append("DNS_ERRORS")
    if run_stats["challenge_like_pages"] > 0:
        quality_flags.append("CHALLENGE_PAGES")

    prev_logs = read_csv_rows(Path(args.run_log))
    if prev_logs:
        prev = prev_logs[-1]
        prev_rows = 0
        try:
            prev_rows = int(prev.get("rows_after_dedupe_this_run", "0"))
        except ValueError:
            prev_rows = 0
        if prev_rows >= 100 and run_stats["rows_after_dedupe_this_run"] < int(prev_rows * 0.3):
            quality_flags.append("ABRUPT_ROW_DROP")

    run_stats["quality_flags"] = "|".join(quality_flags)
    run_log_path = Path(args.run_log)
    run_log_path.parent.mkdir(parents=True, exist_ok=True)
    log_fields = [
        "run_id",
        "started_at_utc",
        "finished_at_utc",
        "cards_attempted",
        "cards_with_rows",
        "zero_row_cards",
        "pages_fetched",
        "page_errors",
        "dns_errors",
        "challenge_like_pages",
        "parsed_items",
        "dropped_title_filters",
        "dropped_card_match",
        "dropped_listing_mode",
        "dropped_old_date",
        "rows_after_filter_before_dedupe",
        "rows_after_dedupe_this_run",
        "existing_rows_before_append",
        "new_unique_appended",
        "rows_written_total",
        "quality_flags",
    ]
    write_header = not run_log_path.exists() or os.path.getsize(run_log_path) == 0
    with run_log_path.open("a", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=log_fields)
        if write_header:
            w.writeheader()
        w.writerow({k: run_stats.get(k, "") for k in log_fields})

    print(f"wrote {run_stats['rows_written_total']} rows -> {output_path}")
    if interrupted:
        print("run_interrupted=1")
    if run_stats["quality_flags"]:
        print(f"quality_flags={run_stats['quality_flags']}")


if __name__ == "__main__":
    main()
