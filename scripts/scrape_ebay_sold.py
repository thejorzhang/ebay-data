#!/usr/bin/env python3
from __future__ import annotations

import argparse
import concurrent.futures
import http.cookiejar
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
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Optional

from catalog_tools import (
    connect_db,
    ensure_schema,
    fetch_existing_raw_state,
    fetch_query_rows,
    insert_scrape_run,
    mark_scrape_attempts,
    upsert_raw_rows,
    update_scrape_state_from_raw_rows,
)
from scraper_status import build_status_payload, looks_like_challenge, stop_requested, write_status_json


MONEY_RE = re.compile(r"(?:US\s*)?\$\s*([0-9,]+(?:\.[0-9]{2})?)", re.IGNORECASE)
ITEM_BLOCK_RE = re.compile(r'<li[^>]*\bid=item[0-9a-f]+[^>]*\bclass="[^"]*s-card[^"]*"', re.IGNORECASE)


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


def listing_id_from_url(url: str) -> str:
    for pattern in (r"/itm/(?:[^/]+/)?(\d{9,15})", r"/(\d{9,15})(?:\?|$)"):
        m = re.search(pattern, url)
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


def build_url(query_text: str, page: int, listing_mode: str) -> str:
    params = {
        "_nkw": query_text,
        "LH_Sold": "1",
        "LH_Complete": "1",
        "_pgn": str(page),
        "_ipg": "240",
    }
    if listing_mode == "auction_only":
        params["LH_Auction"] = "1"
    elif listing_mode == "fixed_only":
        params["LH_BIN"] = "1"
    return "https://www.ebay.com/sch/i.html?" + urllib.parse.urlencode(params)


def build_http_opener(ssl_context: ssl.SSLContext) -> urllib.request.OpenerDirector:
    cookie_jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(cookie_jar),
        urllib.request.HTTPSHandler(context=ssl_context),
    )
    opener.addheaders = [
        (
            "User-Agent",
            (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36"
            ),
        ),
        ("Accept-Language", "en-US,en;q=0.9"),
        ("Cache-Control", "no-cache"),
        ("Pragma", "no-cache"),
    ]
    return opener


def is_cert_verify_error(exc: BaseException) -> bool:
    text = str(exc).lower()
    if "certificate verify failed" in text:
        return True
    reason = getattr(exc, "reason", None)
    return isinstance(reason, ssl.SSLCertVerificationError) or "certificate verify failed" in str(reason).lower()


def fetch_html(
    opener: urllib.request.OpenerDirector,
    fallback_opener: urllib.request.OpenerDirector | None,
    url: str,
    timeout_seconds: int,
    retries: int,
    retry_backoff_seconds: float,
    retry_jitter_seconds: float,
    stats: dict[str, int] | None = None,
) -> str:
    req = urllib.request.Request(url, method="GET")
    attempts = max(1, retries + 1)
    for attempt in range(1, attempts + 1):
        try:
            with opener.open(req, timeout=timeout_seconds) as resp:
                return resp.read().decode("utf-8", errors="ignore")
        except urllib.error.URLError as exc:
            if fallback_opener is not None and is_cert_verify_error(exc):
                if stats is not None:
                    stats["tls_verify_errors"] = int(stats.get("tls_verify_errors", 0)) + 1
                    stats["tls_fallback_used"] = int(stats.get("tls_fallback_used", 0)) + 1
                with fallback_opener.open(req, timeout=timeout_seconds) as resp:
                    return resp.read().decode("utf-8", errors="ignore")
            if attempt >= attempts:
                raise
            sleep_s = (retry_backoff_seconds * attempt) + (random.random() * max(0.0, retry_jitter_seconds))
            if sleep_s > 0:
                time.sleep(sleep_s)
        except (
            TimeoutError,
            http.client.IncompleteRead,
            ConnectionResetError,
        ):
            if attempt >= attempts:
                raise
            sleep_s = (retry_backoff_seconds * attempt) + (random.random() * max(0.0, retry_jitter_seconds))
            if sleep_s > 0:
                time.sleep(sleep_s)
    raise RuntimeError("unreachable fetch_html retry loop")


def page_looks_like_challenge(page_html: str) -> bool:
    return looks_like_challenge(page_html)


def parse_item_location(block: str) -> str:
    location = extract_first(r'>\s*Located in\s+([^<]+)</span>', block)
    return clean_text(location)


def parse_items_from_html(page_html: str) -> list[dict[str, str]]:
    starts = [m.start() for m in ITEM_BLOCK_RE.finditer(page_html)]
    blocks: list[str] = []
    for idx, start in enumerate(starts):
        end = starts[idx + 1] if idx + 1 < len(starts) else page_html.find("</ul>", start)
        if end == -1:
            end = len(page_html)
        blocks.append(page_html[start:end])

    rows: list[dict[str, str]] = []
    for position, block in enumerate(blocks, start=1):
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

        rows.append(
            {
                "position_on_page": str(position),
                "title": title,
                "url": canonical_item_url(html.unescape(link)),
                "listing_id": listing_id_from_url(link),
                "price": parse_money(clean_text(price_html)),
                "shipping": parse_money(clean_text(shipping_html)),
                "sold_date": sold_date,
                "listing_type": listing_format(clean_text(block)),
                "bid_count": parse_bid_count(clean_text(block)),
                "item_location": parse_item_location(block),
            }
        )
    return rows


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


def page_numbers(max_pages: int):
    page = 1
    while max_pages <= 0 or page <= max_pages:
        yield page
        page += 1


def load_queries(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as f:
        rows = [row for row in csv.DictReader(f) if (row.get("enabled") or "1").strip() != "0"]
    return rows


def read_csv_rows(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def dedupe_key(row: dict[str, str]) -> tuple[str, str, str, str, str]:
    listing_id = (row.get("listing_id") or "").strip()
    if listing_id:
        return (
            (row.get("query_id") or "").strip(),
            (row.get("page") or "").strip(),
            "listing_id",
            listing_id,
            "",
        )
    return (
        (row.get("query_id") or "").strip(),
        (row.get("page") or "").strip(),
        "fallback",
        (row.get("title") or "").strip().lower(),
        (row.get("price") or "").strip(),
    )


def scan_existing_output(
    path: Path,
    need_seen: bool,
    need_query_cutoffs: bool,
) -> tuple[int, set[tuple[str, str, str, str, str]], Optional[date], dict[str, date]]:
    if not path.exists():
        return 0, set(), None, {}

    count = 0
    seen: set[tuple[str, str, str, str, str]] = set()
    latest: Optional[date] = None
    query_cutoffs: dict[str, date] = {}
    with path.open("r", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            count += 1
            if need_seen:
                seen.add(dedupe_key(row))
            sold = parse_sold_date(row.get("sold_date", ""))
            if sold and (latest is None or sold > latest):
                latest = sold
            if need_query_cutoffs and sold:
                query_id = (row.get("query_id") or "").strip()
                if query_id and (query_id not in query_cutoffs or sold > query_cutoffs[query_id]):
                    query_cutoffs[query_id] = sold
    return count, seen, latest, query_cutoffs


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


def main() -> None:
    parser = argparse.ArgumentParser(description="Scrape raw sold eBay listing rows from generated queries")
    parser.add_argument("--queries", default="", help="Optional queries.csv export from generate_queries.py")
    parser.add_argument("--output", default="", help="Optional raw listings CSV export")
    parser.add_argument("--run-log", default="data/processed/scrape_run_log.csv", help="Run log CSV")
    parser.add_argument("--db", default="", help="Optional SQLite database path for primary storage")
    parser.add_argument("--append-existing", action="store_true", help="Append unseen raw rows only")
    parser.add_argument("--limit-queries", type=int, default=0, help="Optional cap on number of queries to run")
    parser.add_argument("--max-pages", type=int, default=3, help="Pages per query; 0 means no page cap")
    parser.add_argument("--stop-on-empty-pages", type=int, default=2, help="Stop query after N empty pages")
    parser.add_argument("--delay-seconds", type=float, default=1.0, help="Base delay between page requests")
    parser.add_argument(
        "--request-jitter-seconds",
        type=float,
        default=0.35,
        help="Randomized extra sleep [0, jitter] after each page fetch",
    )
    parser.add_argument("--request-timeout-seconds", type=int, default=30, help="HTTP timeout per page request")
    parser.add_argument("--request-retries", type=int, default=2, help="Retries per page request on transient errors")
    parser.add_argument(
        "--request-retry-backoff-seconds",
        type=float,
        default=1.0,
        help="Linear retry backoff base",
    )
    parser.add_argument(
        "--request-retry-jitter-seconds",
        type=float,
        default=0.4,
        help="Random retry jitter range [0, jitter]",
    )
    parser.add_argument("--page-retries", type=int, default=1, help="Retry a page after a content-based challenge")
    parser.add_argument("--workers", type=int, default=1, help="Concurrent query workers")
    parser.add_argument("--checkpoint-every-queries", type=int, default=0, help="Write partial output every N queries")
    parser.add_argument(
        "--listing-mode",
        choices=["both", "auction_only", "fixed_only"],
        default="both",
        help="Scope the search request to sold listing types",
    )
    parser.add_argument("--ca-bundle", default="", help="Path to custom CA bundle PEM file")
    parser.add_argument(
        "--insecure-skip-tls-verify",
        action="store_true",
        help="Disable TLS certificate verification (temporary fallback only)",
    )
    parser.add_argument(
        "--since-last-sold-date",
        action="store_true",
        help="Only keep listings newer than the latest sold_date already in --output",
    )
    parser.add_argument("--since-date", default="", help="Only keep listings newer than YYYY-MM-DD")
    parser.add_argument("--status-json", default="", help="Optional machine-readable run status JSON")
    parser.add_argument("--stop-file", default="", help="Optional file path whose presence requests a graceful stop")
    parser.add_argument(
        "--stop-on-older-pages",
        type=int,
        default=1,
        help="When cutoff is enabled, stop query after N older-only pages",
    )
    args = parser.parse_args()

    output_path = Path(args.output) if args.output.strip() else None
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)

    conn = None
    if args.db.strip():
        conn = connect_db(Path(args.db))
        ensure_schema(conn)

    if conn is not None:
        queries = fetch_query_rows(conn, enabled_only=True)
        if not queries and args.queries.strip():
            queries = load_queries(Path(args.queries))
    elif args.queries.strip():
        queries = load_queries(Path(args.queries))
    else:
        raise SystemExit("pass either --db with populated queries or --queries")

    if args.limit_queries > 0:
        queries = queries[: args.limit_queries]

    if args.insecure_skip_tls_verify:
        ssl_context = ssl._create_unverified_context()
    elif args.ca_bundle:
        ssl_context = ssl.create_default_context(cafile=args.ca_bundle)
    else:
        ssl_context = ssl.create_default_context()
    opener = build_http_opener(ssl_context)
    insecure_fallback_opener = None if args.insecure_skip_tls_verify else build_http_opener(ssl._create_unverified_context())

    existing_before = 0
    existing_seen: set[tuple[str, str, str, str, str]] = set()
    query_cutoff_map: dict[str, date] = {}
    if conn is not None and (args.append_existing or args.since_last_sold_date):
        existing_before, existing_seen, _latest_existing_sold_date, query_cutoff_map = fetch_existing_raw_state(
            conn,
            need_seen=args.append_existing,
            need_query_cutoffs=args.since_last_sold_date,
        )
    elif output_path is not None and output_path.exists() and (args.append_existing or args.since_last_sold_date):
        existing_before, existing_seen, _latest_existing_sold_date, query_cutoff_map = scan_existing_output(
            output_path,
            need_seen=args.append_existing,
            need_query_cutoffs=args.since_last_sold_date,
        )

    cutoff_date: Optional[date] = None
    cutoff_mode = ""
    if args.since_date.strip():
        cutoff_date = parse_sold_date(args.since_date.strip())
        if cutoff_date is None:
            raise SystemExit(f"invalid --since-date '{args.since_date}'; expected YYYY-MM-DD")
        cutoff_mode = "manual_global"
    elif args.since_last_sold_date:
        cutoff_mode = "per_query"

    if cutoff_date:
        print(f"cutoff_sold_date={cutoff_date.isoformat()} (keeping newer listings only)")
    elif cutoff_mode == "per_query":
        print("cutoff_mode=per_query (keeping newer listings only per query_id when existing rows are found)")

    fieldnames = [
        "source",
        "query_id",
        "query_text",
        "query_variant",
        "card_key",
        "card_no",
        "player",
        "set_name",
        "page",
        "position_on_page",
        "title",
        "listing_id",
        "sold_date",
        "price",
        "shipping",
        "item_location",
        "listing_type",
        "bid_count",
        "scraped_at_utc",
        "url",
    ]
    scraped_at_utc = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run_stats: dict[str, int | str] = {
        "run_id": run_id,
        "started_at_utc": scraped_at_utc,
        "queries_attempted": len(queries),
        "queries_with_rows": 0,
        "zero_row_queries": 0,
        "pages_fetched": 0,
        "page_errors": 0,
        "dns_errors": 0,
        "challenge_like_pages": 0,
        "parsed_items": 0,
        "dropped_old_date": 0,
        "tls_fallback_used": 0,
        "tls_verify_errors": 0,
        "rows_after_dedupe_this_run": 0,
        "existing_rows_before_append": 0,
        "new_unique_appended": 0,
        "rows_written_total": 0,
        "quality_flags": "",
        "tls_fallback_used": 0,
        "tls_verify_errors": 0,
        "cutoff_mode": cutoff_mode,
        "per_query_cutoffs_active": 1 if cutoff_mode == "per_query" else 0,
    }
    status_path = args.status_json.strip()
    stop_file = args.stop_file.strip()

    def emit_status(state: str, **fields: object) -> None:
        if not status_path:
            return
        snapshot: dict[str, object] = dict(run_stats)
        snapshot.update(fields)
        snapshot.update(
            {
                "run_id": run_id,
                "started_at_utc": scraped_at_utc,
                "queries_attempted": len(queries),
                "output": str(output_path) if output_path is not None else "",
                "run_log": str(Path(args.run_log)),
            }
        )
        payload = build_status_payload("scrape_ebay_sold_http", state, **snapshot)
        write_status_json(status_path, payload)

    emit_status("running", stage="initializing")
    out_rows: list[dict[str, str]] = []
    db_rows_written: list[dict[str, str]] = []
    processed_queries = 0
    flushed_new_rows = 0
    seen_global = set(existing_seen)

    def scrape_one_query(i: int, query_row: dict[str, str]) -> tuple[int, dict[str, str], list[dict[str, str]], dict[str, int]]:
        local_stats = {
            "pages_fetched": 0,
            "page_errors": 0,
            "dns_errors": 0,
            "challenge_like_pages": 0,
            "parsed_items": 0,
            "dropped_old_date": 0,
            "tls_fallback_used": 0,
            "tls_verify_errors": 0,
        }
        query_text = (query_row.get("query_text") or "").strip()
        query_id = (query_row.get("query_id") or "").strip()
        query_cutoff_date = cutoff_date if cutoff_mode == "manual_global" else query_cutoff_map.get(query_id)
        if cutoff_mode == "per_query" and query_cutoff_date:
            print(f"[{i}/{len(queries)}] query_cutoff_sold_date={query_cutoff_date.isoformat()} query_id={query_id}")
        raw_rows: list[dict[str, str]] = []
        consecutive_empty_pages = 0
        consecutive_older_pages = 0

        for page in page_numbers(args.max_pages):
            if stop_requested(stop_file):
                local_stats["stop_requested"] = 1
                break
            url = build_url(query_text=query_text, page=page, listing_mode=args.listing_mode)
            page_success = False
            items: list[dict[str, str]] = []
            for attempt in range(1, args.page_retries + 2):
                try:
                    local_stats["pages_fetched"] += 1
                    page_html = fetch_html(
                        opener=opener,
                        fallback_opener=insecure_fallback_opener,
                        url=url,
                        timeout_seconds=args.request_timeout_seconds,
                        retries=args.request_retries,
                        retry_backoff_seconds=args.request_retry_backoff_seconds,
                        retry_jitter_seconds=args.request_retry_jitter_seconds,
                        stats=local_stats,
                    )
                    if page_looks_like_challenge(page_html):
                        local_stats["challenge_like_pages"] += 1
                        print(f"[{i}/{len(queries)}] challenge-like page {query_row['query_id']} p{page} attempt {attempt}")
                        if attempt <= args.page_retries:
                            sleep_s = max(0.0, args.request_retry_backoff_seconds * attempt)
                            if sleep_s > 0:
                                time.sleep(sleep_s)
                            continue
                        consecutive_empty_pages += 1
                        break

                    items = parse_items_from_html(page_html)
                    local_stats["parsed_items"] += len(items)
                    if len(items) == 0:
                        consecutive_empty_pages += 1
                    else:
                        consecutive_empty_pages = 0
                    page_success = True
                    break
                except Exception as exc:  # noqa: BLE001
                    local_stats["page_errors"] += 1
                    if is_cert_verify_error(exc):
                        local_stats["tls_verify_errors"] += 1
                        print(f"[{i}/{len(queries)}] tls verify failed for {query_row['query_id']} p{page}")
                    if any(
                        x in str(exc).lower()
                        for x in ["nodename nor servname", "name or service not known", "temporary failure in name resolution"]
                    ):
                        local_stats["dns_errors"] += 1
                    print(f"[{i}/{len(queries)}] page error {query_row['query_id']} p{page} attempt {attempt}: {exc}")
                    if attempt <= args.page_retries:
                        sleep_s = max(0.0, args.request_retry_backoff_seconds * attempt)
                        if sleep_s > 0:
                            time.sleep(sleep_s)
                        continue
                    break

            page_dates = [parse_sold_date(item.get("sold_date", "")) for item in items]
            page_dates = [d for d in page_dates if d is not None]
            if query_cutoff_date and page_dates and all(d <= query_cutoff_date for d in page_dates):
                consecutive_older_pages += 1
            else:
                consecutive_older_pages = 0

            for item in items:
                sold = parse_sold_date(item.get("sold_date", ""))
                if query_cutoff_date and sold and sold <= query_cutoff_date:
                    local_stats["dropped_old_date"] += 1
                    continue
                raw_rows.append(
                    {
                        "source": "ebay_scrape_raw",
                        "query_id": (query_row.get("query_id") or "").strip(),
                        "query_text": query_text,
                        "query_variant": (query_row.get("query_variant") or "").strip(),
                        "card_key": (query_row.get("card_key") or "").strip(),
                        "card_no": (query_row.get("card_no") or "").strip(),
                        "player": (query_row.get("player") or "").strip(),
                        "set_name": (query_row.get("set_name") or "").strip(),
                        "page": str(page),
                        "position_on_page": item["position_on_page"],
                        "title": item["title"],
                        "listing_id": item["listing_id"],
                        "sold_date": item["sold_date"],
                        "price": item["price"],
                        "shipping": item["shipping"],
                        "item_location": item["item_location"],
                        "listing_type": item["listing_type"],
                        "bid_count": item["bid_count"],
                        "scraped_at_utc": scraped_at_utc,
                        "url": item["url"],
                    }
                )

            if stop_requested(stop_file):
                local_stats["stop_requested"] = 1
                break
            if args.stop_on_empty_pages > 0 and consecutive_empty_pages >= args.stop_on_empty_pages:
                break
            if query_cutoff_date and args.stop_on_older_pages > 0 and consecutive_older_pages >= args.stop_on_older_pages:
                break

            sleep_s = max(0.0, args.delay_seconds) + random.random() * max(0.0, args.request_jitter_seconds)
            if sleep_s > 0:
                time.sleep(sleep_s)

        seen_local = set()
        deduped: list[dict[str, str]] = []
        for row in raw_rows:
            key = dedupe_key(row)
            if key in seen_local:
                continue
            seen_local.add(key)
            deduped.append(row)
        return i, query_row, deduped, local_stats

    def process_query_result(i: int, query_row: dict[str, str], deduped: list[dict[str, str]], local_stats: dict[str, int]) -> None:
        nonlocal processed_queries, flushed_new_rows, out_rows, db_rows_written
        processed_queries += 1
        for key, value in local_stats.items():
            run_stats[key] = int(run_stats.get(key, 0)) + value

        run_stats["rows_after_dedupe_this_run"] = int(run_stats["rows_after_dedupe_this_run"]) + len(deduped)
        if deduped:
            run_stats["queries_with_rows"] = int(run_stats["queries_with_rows"]) + 1
        else:
            run_stats["zero_row_queries"] = int(run_stats["zero_row_queries"]) + 1

        if args.append_existing:
            for row in deduped:
                key = dedupe_key(row)
                if key in seen_global:
                    continue
                seen_global.add(key)
                out_rows.append(row)
        else:
            out_rows.extend(deduped)

        emit_status(
            "running",
            current_query_index=i,
            current_query_id=(query_row.get("query_id") or "").strip(),
            pages_fetched=int(run_stats["pages_fetched"]),
            page_errors=int(run_stats["page_errors"]),
            challenge_like_pages=int(run_stats["challenge_like_pages"]),
            parsed_items=int(run_stats["parsed_items"]),
            rows_after_dedupe_this_run=int(run_stats["rows_after_dedupe_this_run"]),
            queries_with_rows=int(run_stats["queries_with_rows"]),
            zero_row_queries=int(run_stats["zero_row_queries"]),
            cutoff_mode=cutoff_mode,
            per_query_cutoffs_active=int(run_stats["per_query_cutoffs_active"]),
        )
        print(f"[{i}/{len(queries)}] {query_row['query_id']} -> {len(deduped)} raw rows")
        if args.checkpoint_every_queries > 0 and processed_queries % args.checkpoint_every_queries == 0:
            if args.append_existing and out_rows and output_path is not None:
                db_rows_written.extend(out_rows)
                append_csv_rows(output_path, fieldnames, out_rows)
                flushed_new_rows += len(out_rows)
                out_rows = []
                print(f"checkpoint appended {flushed_new_rows} new rows -> {output_path}")
            elif not args.append_existing and output_path is not None:
                db_rows_written = list(out_rows)
                overwrite_csv_rows(output_path, fieldnames, out_rows)
                print(f"checkpoint wrote {len(out_rows)} rows -> {output_path}")
            emit_status(
                "checkpointing",
                checkpoint_every_queries=args.checkpoint_every_queries,
                checkpointed_rows=len(out_rows),
                new_unique_appended=flushed_new_rows,
            )
        if int(local_stats.get("stop_requested", 0)) == 1:
            raise KeyboardInterrupt

    interrupted = False
    try:
        card_args = list(enumerate(queries, start=1))
        if args.workers <= 1:
            for i, query_row in card_args:
                process_query_result(*scrape_one_query(i, query_row))
        else:
            with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.workers), thread_name_prefix="scrape") as ex:
                futures = [ex.submit(scrape_one_query, i, query_row) for i, query_row in card_args]
                for future in concurrent.futures.as_completed(futures):
                    process_query_result(*future.result())
    except KeyboardInterrupt:
        interrupted = True
        print("keyboard interrupt received; writing partial results")
        emit_status(
            "interrupted",
            message="keyboard interrupt received; writing partial results",
            rows_after_dedupe_this_run=int(run_stats["rows_after_dedupe_this_run"]),
        )

    written_rows = list(db_rows_written) + list(out_rows)
    if args.append_existing and output_path is not None:
        append_csv_rows(output_path, fieldnames, out_rows)
        appended_total = flushed_new_rows + len(out_rows)
        run_stats["existing_rows_before_append"] = existing_before
        run_stats["new_unique_appended"] = appended_total
        run_stats["rows_written_total"] = existing_before + appended_total
    elif not args.append_existing and output_path is not None:
        overwrite_csv_rows(output_path, fieldnames, out_rows)
        run_stats["existing_rows_before_append"] = 0
        run_stats["new_unique_appended"] = len(out_rows)
        run_stats["rows_written_total"] = len(out_rows)
    else:
        run_stats["existing_rows_before_append"] = existing_before
        run_stats["new_unique_appended"] = flushed_new_rows + len(out_rows) if args.append_existing else len(out_rows)
        run_stats["rows_written_total"] = existing_before + int(run_stats["new_unique_appended"]) if args.append_existing else len(out_rows)

    quality_flags: list[str] = []
    if int(run_stats["queries_attempted"]) > 0:
        zero_rate = int(run_stats["zero_row_queries"]) / int(run_stats["queries_attempted"])
        if zero_rate >= 0.8:
            quality_flags.append(f"HIGH_ZERO_RATE:{zero_rate:.2f}")
    if int(run_stats["dns_errors"]) > 0:
        quality_flags.append("DNS_ERRORS")
    if int(run_stats["challenge_like_pages"]) > 0:
        quality_flags.append("CHALLENGE_PAGES")

    prev_logs = read_csv_rows(Path(args.run_log))
    if prev_logs:
        prev = prev_logs[-1]
        try:
            prev_rows = int(prev.get("rows_after_dedupe_this_run", "0"))
        except ValueError:
            prev_rows = 0
        if prev_rows >= 100 and int(run_stats["rows_after_dedupe_this_run"]) < int(prev_rows * 0.3):
            quality_flags.append("ABRUPT_ROW_DROP")

    run_stats["quality_flags"] = "|".join(quality_flags)
    run_stats["finished_at_utc"] = datetime.now(timezone.utc).replace(microsecond=0).isoformat()

    run_log_path = Path(args.run_log)
    run_log_path.parent.mkdir(parents=True, exist_ok=True)
    log_fields = [
        "run_id",
        "started_at_utc",
        "finished_at_utc",
        "queries_attempted",
        "queries_with_rows",
        "zero_row_queries",
        "pages_fetched",
        "page_errors",
        "dns_errors",
        "challenge_like_pages",
        "tls_fallback_used",
        "tls_verify_errors",
        "parsed_items",
        "dropped_old_date",
        "rows_after_dedupe_this_run",
        "existing_rows_before_append",
        "new_unique_appended",
        "rows_written_total",
        "quality_flags",
        "cutoff_mode",
        "per_query_cutoffs_active",
    ]
    write_header = not run_log_path.exists() or os.path.getsize(run_log_path) == 0
    with run_log_path.open("a", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=log_fields)
        if write_header:
            writer.writeheader()
        writer.writerow({key: run_stats.get(key, "") for key in log_fields})

    if conn is not None:
        run_item_ids = [(row.get("query_id") or "").strip() for row in queries]
        mark_scrape_attempts(conn, item_ids=[item_id for item_id in run_item_ids if item_id], run_id=run_id, scraped_at_utc=run_stats["finished_at_utc"], status="ok" if not interrupted else "interrupted")
        if written_rows:
            upsert_raw_rows(conn, written_rows, run_id=run_id)
            update_scrape_state_from_raw_rows(conn, rows=written_rows, run_id=run_id, scraped_at_utc=run_stats["finished_at_utc"])
        insert_scrape_run(conn, run_stats, component="scrape_ebay_sold_http")

    emit_status(
        "completed" if not interrupted else "interrupted",
        finished_at_utc=run_stats["finished_at_utc"],
        existing_rows_before_append=run_stats["existing_rows_before_append"],
        new_unique_appended=run_stats["new_unique_appended"],
        rows_written_total=run_stats["rows_written_total"],
        quality_flags=run_stats["quality_flags"],
    )

    if output_path is not None:
        print(f"wrote {run_stats['rows_written_total']} rows -> {output_path}")
    elif conn is not None:
        print(f"wrote {run_stats['rows_written_total']} rows -> {args.db}")
    if interrupted:
        print("run_interrupted=1")
    if run_stats["quality_flags"]:
        print(f"quality_flags={run_stats['quality_flags']}")


if __name__ == "__main__":
    main()
