#!/usr/bin/env python3
from __future__ import annotations

import argparse
import csv
import os
import random
import time
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Optional

from selenium import webdriver
from selenium.common.exceptions import SessionNotCreatedException, TimeoutException, WebDriverException
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from scraper_status import build_status_payload, stop_requested, write_status_json
from scrape_ebay_sold import (
    append_csv_rows,
    build_url,
    canonical_item_url,
    dedupe_key,
    listing_format,
    listing_id_from_url,
    load_queries,
    overwrite_csv_rows,
    page_numbers,
    parse_bid_count,
    parse_money,
    parse_sold_date,
    read_csv_rows,
    scan_existing_output,
)


CHALLENGE_MARKERS = [
    "captcha",
    "pardon the interruption",
    "challenge",
    "robot",
    "security measure",
]


def format_elapsed(seconds: float) -> str:
    total = max(0, int(seconds))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"


def log_with_elapsed(start_monotonic: float, message: str) -> None:
    elapsed = format_elapsed(time.monotonic() - start_monotonic)
    print(f"[elapsed {elapsed}] {message}", flush=True)


def page_has_challenge(page_source: str, title: str, current_url: str) -> bool:
    title_lower = (title or "").lower()
    url_lower = (current_url or "").lower()
    source_lower = (page_source or "").lower()

    explicit_source_markers = [
        "pardon the interruption",
        "complete the security check",
        "to help keep ebay a safe place",
        "please verify yourself",
        "enter the characters you see",
    ]

    if any(marker in title_lower for marker in CHALLENGE_MARKERS):
        return True
    if any(marker in url_lower for marker in ["captcha", "challenge", "robot", "verify"]):
        return True
    return any(marker in source_lower for marker in explicit_source_markers)


def save_debug_artifacts(debug_dir: str, prefix: str, driver: webdriver.Chrome, page_source: str) -> None:
    if not debug_dir:
        return
    path = Path(debug_dir)
    path.mkdir(parents=True, exist_ok=True)
    html_path = path / f"{prefix}.html"
    png_path = path / f"{prefix}.png"
    meta_path = path / f"{prefix}.txt"
    html_path.write_text(page_source or "", encoding="utf-8")
    try:
        driver.save_screenshot(str(png_path))
    except Exception:
        pass
    meta_path.write_text(
        f"url={driver.current_url}\n"
        f"title={driver.title}\n",
        encoding="utf-8",
    )


def build_driver(args: argparse.Namespace) -> webdriver.Chrome:
    options = Options()
    options.page_load_strategy = "eager"
    if args.chrome_binary:
        options.binary_location = args.chrome_binary
    if args.user_data_dir:
        options.add_argument(f"--user-data-dir={args.user_data_dir}")
    if args.user_data_dir and args.profile_directory:
        options.add_argument(f"--profile-directory={args.profile_directory}")
    options.add_argument("--disable-blink-features=AutomationControlled")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--remote-debugging-port=0")
    options.add_argument("--no-first-run")
    options.add_argument("--no-default-browser-check")
    options.add_experimental_option("excludeSwitches", ["enable-automation"])
    options.add_experimental_option("useAutomationExtension", False)
    if args.headless:
        options.add_argument("--headless=new")
    service = Service(executable_path=args.chromedriver) if args.chromedriver else None
    try:
        driver = webdriver.Chrome(service=service, options=options)
    except SessionNotCreatedException as exc:
        profile_hint = ""
        if args.user_data_dir:
            profile_hint = (
                " Chrome failed to start with the requested profile. If regular Chrome is open, quit it first,"
                " or use a dedicated scraper profile directory instead of your live daily profile."
            )
        raise SystemExit(
            "Could not start Chrome for Selenium."
            f"{profile_hint}"
            " A reliable pattern is:"
            " --user-data-dir \"$HOME/.chrome-scraper-profile\""
            " and omit --profile-directory on the first run."
            f" Original error: {exc}"
        ) from exc
    driver.set_page_load_timeout(args.page_load_timeout_seconds)
    driver.execute_cdp_cmd(
        "Page.addScriptToEvaluateOnNewDocument",
        {
            "source": """
Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
window.chrome = window.chrome || { runtime: {} };
Object.defineProperty(navigator, 'languages', {get: () => ['en-US', 'en']});
Object.defineProperty(navigator, 'plugins', {get: () => [1, 2, 3]});
""",
        },
    )
    return driver


def fetch_page(driver: webdriver.Chrome, url: str, settle_seconds: float, selector_wait_seconds: float) -> str:
    driver.get(url)
    if selector_wait_seconds > 0:
        try:
            WebDriverWait(driver, selector_wait_seconds).until(
                EC.presence_of_element_located((By.CSS_SELECTOR, "li.s-card, li.s-item"))
            )
        except TimeoutException:
            pass
    if settle_seconds > 0:
        time.sleep(settle_seconds)
    return driver.title


def extract_items_from_dom(driver: webdriver.Chrome) -> list[dict[str, str]]:
    script = """
const cards = Array.from(document.querySelectorAll('li.s-card, li.s-item'));
return cards.map((card, index) => {
  const linkEl = card.querySelector('a.s-card__link, a.s-item__link');
  const titleEl = card.querySelector('.s-card__title, .s-item__title');
  const priceEl = card.querySelector('.s-card__price, .s-item__price');
  const shippingEl = card.querySelector('.s-item__shipping, .su-styled-text.secondary.large');
  const soldEl = card.querySelector('.s-item__caption--signal, span[aria-label="Sold Item"]');
  return {
    position_on_page: String(index + 1),
    title: titleEl ? titleEl.innerText : '',
    url: linkEl ? linkEl.href : '',
    price_text: priceEl ? priceEl.innerText : '',
    shipping_text: shippingEl ? shippingEl.innerText : '',
    sold_text: soldEl ? soldEl.innerText : '',
    block_text: card.innerText || '',
  };
});
"""
    raw_items = driver.execute_script(script) or []
    items: list[dict[str, str]] = []
    for item in raw_items:
        title = (item.get("title") or "").replace("New Listing", "").strip()
        url = (item.get("url") or "").strip()
        if not title or not url or title.lower() in {"shop on ebay", "new listing"}:
            continue
        sold_text = item.get("sold_text") or ""
        sold_date = ""
        if sold_text:
            import re

            match = re.search(r"Sold\s+([A-Za-z]{3}\s+\d{1,2},\s+\d{4})", sold_text)
            if match:
                sold_date = match.group(1)
        block_text = item.get("block_text") or ""
        items.append(
            {
                "position_on_page": item.get("position_on_page") or "",
                "title": title,
                "url": canonical_item_url(url),
                "listing_id": listing_id_from_url(url),
                "price": parse_money(item.get("price_text") or ""),
                "shipping": parse_money(item.get("shipping_text") or ""),
                "sold_date": sold_date,
                "listing_type": listing_format(block_text),
                "bid_count": parse_bid_count(block_text),
            }
        )
    return items


def maybe_wait_out_challenge(
    driver: webdriver.Chrome,
    title: str,
    challenge_wait_seconds: int,
    poll_seconds: float,
) -> tuple[str, bool]:
    page_source = ""
    try:
        page_source = driver.page_source
    except Exception:
        pass
    if not page_has_challenge(page_source, title, driver.current_url):
        return title, False
    if challenge_wait_seconds <= 0:
        return title, True

    print(
        "challenge-like page detected "
        f"url={driver.current_url} title={title!r}; waiting up to {challenge_wait_seconds}s for it to clear",
        flush=True,
    )
    deadline = time.time() + challenge_wait_seconds
    while time.time() < deadline:
        time.sleep(max(0.5, poll_seconds))
        title = driver.title
        try:
            page_source = driver.page_source
        except Exception:
            page_source = ""
        if not page_has_challenge(page_source, title, driver.current_url):
            print("challenge cleared; resuming", flush=True)
            return title, False
    try:
        page_source = driver.page_source
    except Exception:
        page_source = ""
    return title, page_has_challenge(page_source, title, driver.current_url)


def main() -> None:
    parser = argparse.ArgumentParser(description="Scrape raw sold eBay listings through a real Chrome browser")
    parser.add_argument("--queries", required=True, help="queries.csv from generate_queries.py")
    parser.add_argument("--output", required=True, help="Output raw listings CSV")
    parser.add_argument("--run-log", default="data/processed/scrape_run_log_browser.csv", help="Run log CSV")
    parser.add_argument("--append-existing", action="store_true", help="Append unseen raw rows only")
    parser.add_argument("--limit-queries", type=int, default=0, help="Optional cap on number of queries to run")
    parser.add_argument("--max-pages", type=int, default=3, help="Pages per query; 0 means no page cap")
    parser.add_argument("--stop-on-empty-pages", type=int, default=2, help="Stop query after N empty pages")
    parser.add_argument("--delay-seconds", type=float, default=2.5, help="Base delay between page requests")
    parser.add_argument(
        "--request-jitter-seconds",
        type=float,
        default=1.0,
        help="Randomized extra sleep [0, jitter] after each page fetch",
    )
    parser.add_argument("--checkpoint-every-queries", type=int, default=10, help="Write partial output every N queries")
    parser.add_argument(
        "--listing-mode",
        choices=["both", "auction_only", "fixed_only"],
        default="both",
        help="Scope the search request to sold listing types",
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
    parser.add_argument("--chromedriver", default="", help="Optional explicit chromedriver path")
    parser.add_argument("--chrome-binary", default="", help="Optional explicit Chrome binary path")
    parser.add_argument("--user-data-dir", default="", help="Chrome user data dir for persistent cookies/session")
    parser.add_argument("--profile-directory", default="Default", help="Chrome profile name inside user-data-dir")
    parser.add_argument("--headless", action="store_true", help="Run headless; not recommended for manual challenge solving")
    parser.add_argument("--page-load-timeout-seconds", type=int, default=45, help="Browser page load timeout")
    parser.add_argument("--settle-seconds", type=float, default=1.2, help="Extra wait after each navigation")
    parser.add_argument(
        "--selector-wait-seconds",
        type=float,
        default=6.0,
        help="Wait this long for listing card selectors before continuing",
    )
    parser.add_argument(
        "--challenge-wait-seconds",
        type=int,
        default=60,
        help="When a challenge page is detected, wait this long for manual solve before failing the page",
    )
    parser.add_argument(
        "--page-retries",
        type=int,
        default=2,
        help="Retry a page this many times after browser timeout/renderer failure",
    )
    parser.add_argument(
        "--retry-refresh-seconds",
        type=float,
        default=1.0,
        help="Wait after refresh/backoff before retrying a page",
    )
    parser.add_argument(
        "--restart-browser-after-failures",
        type=int,
        default=3,
        help="Restart Chrome after this many consecutive page failures",
    )
    parser.add_argument(
        "--debug-dir",
        default="data/raw/browser_debug",
        help="Directory for timeout/challenge HTML, screenshot, and metadata snapshots",
    )
    parser.add_argument(
        "--startup-url",
        default="https://www.ebay.com/",
        help="Page to open first so you can verify the browser session before scraping",
    )
    parser.add_argument(
        "--startup-wait-seconds",
        type=int,
        default=0,
        help="Optional manual wait after opening startup-url",
    )
    args = parser.parse_args()
    started_monotonic = time.monotonic()
    status_path = args.status_json.strip()
    stop_file = args.stop_file.strip()

    queries = load_queries(Path(args.queries))
    if args.limit_queries > 0:
        queries = queries[: args.limit_queries]

    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    existing_before = 0
    existing_seen: set[tuple[str, str, str, str, str]] = set()
    query_cutoff_map: dict[str, date] = {}
    if output_path.exists() and (args.append_existing or args.since_last_sold_date):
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
        "challenge_like_pages": 0,
        "parsed_items": 0,
        "dropped_old_date": 0,
        "rows_after_dedupe_this_run": 0,
        "existing_rows_before_append": 0,
        "new_unique_appended": 0,
        "rows_written_total": 0,
        "quality_flags": "",
        "cutoff_mode": cutoff_mode,
        "per_query_cutoffs_active": 1 if cutoff_mode == "per_query" else 0,
    }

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
                "output": str(output_path),
                "run_log": str(Path(args.run_log)),
            }
        )
        payload = build_status_payload("scrape_ebay_sold_browser", state, **snapshot)
        write_status_json(status_path, payload)

    emit_status("running", stage="initializing")
    out_rows: list[dict[str, str]] = []
    processed_queries = 0
    flushed_new_rows = 0
    seen_global = set(existing_seen)
    consecutive_failures = 0

    def start_driver() -> webdriver.Chrome:
        d = build_driver(args)
        if args.startup_url:
            d.get(args.startup_url)
            if args.startup_wait_seconds > 0:
                log_with_elapsed(
                    started_monotonic,
                    f"startup pause active for {args.startup_wait_seconds}s on {args.startup_url}; "
                    "use this to confirm login/session state",
                )
                time.sleep(args.startup_wait_seconds)
        return d

    driver = start_driver()
    interrupted = False
    try:

        for i, query_row in enumerate(queries, start=1):
            if stop_requested(stop_file):
                interrupted = True
                break
            query_text = (query_row.get("query_text") or "").strip()
            query_id = (query_row.get("query_id") or "").strip()
            query_cutoff_date = cutoff_date if cutoff_mode == "manual_global" else query_cutoff_map.get(query_id)
            if cutoff_mode == "per_query" and query_cutoff_date:
                log_with_elapsed(
                    started_monotonic,
                    f"[{i}/{len(queries)}] query_cutoff_sold_date={query_cutoff_date.isoformat()} query_id={query_id}",
                )
            raw_rows: list[dict[str, str]] = []
            local_stats = {
                "pages_fetched": 0,
                "page_errors": 0,
                "challenge_like_pages": 0,
                "parsed_items": 0,
                "dropped_old_date": 0,
            }
            consecutive_empty_pages = 0
            consecutive_older_pages = 0

            for page in page_numbers(args.max_pages):
                if stop_requested(stop_file):
                    interrupted = True
                    break
                url = build_url(query_text=query_text, page=page, listing_mode=args.listing_mode)
                page_success = False
                last_title = ""
                for attempt in range(1, args.page_retries + 2):
                    try:
                        local_stats["pages_fetched"] += 1
                        title = fetch_page(
                            driver,
                            url=url,
                            settle_seconds=args.settle_seconds,
                            selector_wait_seconds=args.selector_wait_seconds,
                        )
                        last_title = title
                        title, still_blocked = maybe_wait_out_challenge(
                            driver,
                            title=title,
                            challenge_wait_seconds=args.challenge_wait_seconds,
                            poll_seconds=max(1.0, args.settle_seconds),
                        )
                        last_title = title
                        if still_blocked:
                            local_stats["challenge_like_pages"] += 1
                            page_source = driver.page_source
                            save_debug_artifacts(
                                args.debug_dir,
                                f"{query_row['query_id'].replace('|', '_')}_p{page}_challenge",
                                driver,
                                page_source,
                            )
                            consecutive_empty_pages += 1
                            print(f"[{i}/{len(queries)}] challenge persisted {query_row['query_id']} p{page}")
                            break

                        try:
                            items = extract_items_from_dom(driver)
                        except Exception:
                            items = []
                        local_stats["parsed_items"] += len(items)
                        if len(items) == 0:
                            consecutive_empty_pages += 1
                        else:
                            consecutive_empty_pages = 0
                        page_success = True
                        consecutive_failures = 0
                        break
                    except (TimeoutException, WebDriverException) as exc:
                        local_stats["page_errors"] += 1
                        log_with_elapsed(
                            started_monotonic,
                            f"[{i}/{len(queries)}] page error {query_row['query_id']} p{page} "
                            f"attempt {attempt}/{args.page_retries + 1}: {exc}"
                        )
                        try:
                            debug_source = driver.page_source
                        except Exception:
                            debug_source = ""
                        save_debug_artifacts(
                            args.debug_dir,
                            f"{query_row['query_id'].replace('|', '_')}_p{page}_attempt{attempt}_timeout",
                            driver,
                            debug_source,
                        )
                        if attempt <= args.page_retries:
                            try:
                                driver.refresh()
                            except Exception:
                                pass
                            time.sleep(max(0.5, args.retry_refresh_seconds))
                            continue
                        consecutive_failures += 1
                if not page_success and consecutive_failures >= args.restart_browser_after_failures:
                    log_with_elapsed(
                        started_monotonic,
                        f"restarting browser after {consecutive_failures} consecutive page failures",
                    )
                    try:
                        driver.quit()
                    except Exception:
                        pass
                    driver = start_driver()
                    consecutive_failures = 0
                if not page_success:
                    continue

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
                            "source": "ebay_scrape_browser_raw",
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
                            "listing_type": item["listing_type"],
                            "bid_count": item["bid_count"],
                            "scraped_at_utc": scraped_at_utc,
                            "url": item["url"],
                        }
                    )

                if stop_requested(stop_file):
                    interrupted = True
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

            log_with_elapsed(
                started_monotonic,
                f"[{i}/{len(queries)}] {query_row['query_id']} -> {len(deduped)} browser raw rows",
            )
            emit_status(
                "running",
                current_query_index=i,
                current_query_id=query_id,
                pages_fetched=int(run_stats["pages_fetched"]),
                page_errors=int(run_stats["page_errors"]),
                challenge_like_pages=int(run_stats["challenge_like_pages"]),
                parsed_items=int(run_stats["parsed_items"]),
                rows_after_dedupe_this_run=int(run_stats["rows_after_dedupe_this_run"]),
                queries_with_rows=int(run_stats["queries_with_rows"]),
                zero_row_queries=int(run_stats["zero_row_queries"]),
            )
            if args.checkpoint_every_queries > 0 and processed_queries % args.checkpoint_every_queries == 0:
                if args.append_existing and out_rows:
                    append_csv_rows(output_path, fieldnames, out_rows)
                    flushed_new_rows += len(out_rows)
                    out_rows = []
                    log_with_elapsed(
                        started_monotonic,
                        f"checkpoint appended {flushed_new_rows} new rows -> {output_path}",
                    )
                elif not args.append_existing:
                    overwrite_csv_rows(output_path, fieldnames, out_rows)
                    log_with_elapsed(
                        started_monotonic,
                        f"checkpoint wrote {len(out_rows)} rows -> {output_path}",
                    )
                emit_status(
                    "checkpointing",
                    checkpoint_every_queries=args.checkpoint_every_queries,
                    checkpointed_rows=len(out_rows),
                    new_unique_appended=flushed_new_rows,
                )
            if interrupted:
                break
    finally:
        driver.quit()

    if args.append_existing:
        append_csv_rows(output_path, fieldnames, out_rows)
        appended_total = flushed_new_rows + len(out_rows)
        run_stats["existing_rows_before_append"] = existing_before
        run_stats["new_unique_appended"] = appended_total
        run_stats["rows_written_total"] = existing_before + appended_total
    else:
        overwrite_csv_rows(output_path, fieldnames, out_rows)
        run_stats["existing_rows_before_append"] = 0
        run_stats["new_unique_appended"] = len(out_rows)
        run_stats["rows_written_total"] = len(out_rows)

    quality_flags: list[str] = []
    if int(run_stats["queries_attempted"]) > 0:
        zero_rate = int(run_stats["zero_row_queries"]) / int(run_stats["queries_attempted"])
        if zero_rate >= 0.8:
            quality_flags.append(f"HIGH_ZERO_RATE:{zero_rate:.2f}")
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
        "challenge_like_pages",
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

    emit_status(
        "completed" if not interrupted else "interrupted",
        finished_at_utc=run_stats["finished_at_utc"],
        existing_rows_before_append=run_stats["existing_rows_before_append"],
        new_unique_appended=run_stats["new_unique_appended"],
        rows_written_total=run_stats["rows_written_total"],
        quality_flags=run_stats["quality_flags"],
    )
    log_with_elapsed(started_monotonic, f"wrote {run_stats['rows_written_total']} rows -> {output_path}")
    if interrupted:
        log_with_elapsed(started_monotonic, "run_interrupted=1")
    if run_stats["quality_flags"]:
        log_with_elapsed(started_monotonic, f"quality_flags={run_stats['quality_flags']}")


if __name__ == "__main__":
    main()
