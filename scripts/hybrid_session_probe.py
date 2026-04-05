#!/usr/bin/env python3
from __future__ import annotations

import argparse
import http.cookiejar
import ssl
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

from scrape_ebay_sold import build_url, load_queries, parse_items_from_html
from scrape_ebay_sold_browser import build_driver, page_has_challenge
from scraper_status import browser_preflight_report, build_status_payload, looks_like_challenge, write_status_json


def cookiejar_from_selenium(driver_cookies: list[dict], domain_filter: str = "") -> http.cookiejar.CookieJar:
    jar = http.cookiejar.CookieJar()
    for item in driver_cookies:
        domain = item.get("domain") or ""
        if domain_filter and domain_filter not in domain:
            continue
        cookie = http.cookiejar.Cookie(
            version=0,
            name=item["name"],
            value=item["value"],
            port=None,
            port_specified=False,
            domain=domain,
            domain_specified=bool(domain),
            domain_initial_dot=domain.startswith("."),
            path=item.get("path") or "/",
            path_specified=True,
            secure=bool(item.get("secure", False)),
            expires=item.get("expiry"),
            discard=False,
            comment=None,
            comment_url=None,
            rest={"HttpOnly": item.get("httpOnly", False), "SameSite": item.get("sameSite", "")},
            rfc2109=False,
        )
        jar.set_cookie(cookie)
    return jar


def build_opener(cookie_jar: http.cookiejar.CookieJar, user_agent: str, args: argparse.Namespace) -> urllib.request.OpenerDirector:
    handlers: list[urllib.request.BaseHandler] = [urllib.request.HTTPCookieProcessor(cookie_jar)]
    if args.insecure_skip_tls_verify:
        ssl_context = ssl._create_unverified_context()
    elif args.ca_bundle:
        ssl_context = ssl.create_default_context(cafile=args.ca_bundle)
    else:
        ssl_context = ssl.create_default_context()
    handlers.append(urllib.request.HTTPSHandler(context=ssl_context))
    opener = urllib.request.build_opener(*handlers)
    opener.addheaders = [
        ("User-Agent", user_agent),
        ("Accept-Language", "en-US,en;q=0.9"),
        ("Cache-Control", "no-cache"),
        ("Pragma", "no-cache"),
    ]
    return opener


def emit_status(status_path: str, state: str, **fields: object) -> None:
    if not status_path:
        return
    payload = build_status_payload("hybrid_session_probe", state, **fields)
    write_status_json(status_path, payload)


def fetch_with_session(opener: urllib.request.OpenerDirector, url: str, timeout_seconds: int) -> tuple[str, str]:
    req = urllib.request.Request(url, method="GET")
    with opener.open(req, timeout=timeout_seconds) as resp:
        html = resp.read().decode("utf-8", errors="ignore")
        final_url = resp.geturl()
    return html, final_url


def main() -> None:
    parser = argparse.ArgumentParser(description="Probe whether a browser-established eBay session can be reused by HTTP")
    parser.add_argument("--queries", required=True, help="queries.csv from generate_queries.py")
    parser.add_argument("--query-index", type=int, default=1, help="1-based query row to test")
    parser.add_argument("--page", type=int, default=1, help="Page number to fetch")
    parser.add_argument(
        "--listing-mode",
        choices=["both", "auction_only", "fixed_only"],
        default="both",
        help="Scope the search request to sold listing types",
    )
    parser.add_argument("--chromedriver", default="", help="Optional explicit chromedriver path")
    parser.add_argument("--chrome-binary", default="", help="Optional explicit Chrome binary path")
    parser.add_argument("--user-data-dir", default="", help="Chrome user data dir for persistent cookies/session")
    parser.add_argument("--profile-directory", default="Default", help="Chrome profile name inside user-data-dir")
    parser.add_argument("--headless", action="store_true", help="Run headless")
    parser.add_argument("--page-load-timeout-seconds", type=int, default=45, help="Browser page load timeout")
    parser.add_argument("--startup-url", default="https://www.ebay.com/", help="Page to open first")
    parser.add_argument("--startup-wait-seconds", type=int, default=0, help="Manual wait after opening startup-url")
    parser.add_argument("--output-html", default="data/raw/hybrid_probe.html", help="Write fetched HTTP HTML here")
    parser.add_argument("--timeout-seconds", type=int, default=30, help="HTTP timeout for the reused session fetch")
    parser.add_argument("--ca-bundle", default="", help="Path to custom CA bundle PEM file")
    parser.add_argument(
        "--insecure-skip-tls-verify",
        action="store_true",
        help="Disable TLS certificate verification for the HTTP probe",
    )
    parser.add_argument("--status-json", default="", help="Optional machine-readable probe status JSON")
    args = parser.parse_args()

    queries = load_queries(Path(args.queries))
    if args.query_index < 1 or args.query_index > len(queries):
        raise SystemExit(f"--query-index must be between 1 and {len(queries)}")
    query_row = queries[args.query_index - 1]
    query_text = (query_row.get("query_text") or "").strip()
    target_url = build_url(query_text=query_text, page=args.page, listing_mode=args.listing_mode)
    status_path = args.status_json.strip()
    preflight = browser_preflight_report(args)
    preflight_snapshot = {k: v for k, v in preflight.items() if k not in {"component", "state"}}
    emit_status(
        status_path,
        "preflight_ok" if preflight["state"] == "ok" else "preflight_failed",
        query_id=query_row.get("query_id", ""),
        **preflight_snapshot,
    )
    if preflight["issues"]:
        for issue in preflight["issues"]:
            print(f"preflight_issue={issue}")
        raise SystemExit(2)

    emit_status(status_path, "starting", query_id=query_row.get("query_id", ""), target_url=target_url)
    try:
        driver = build_driver(args)
    except SystemExit as exc:
        emit_status(status_path, "failed", query_id=query_row.get("query_id", ""), target_url=target_url, error=str(exc))
        raise
    try:
        if args.startup_url:
            driver.get(args.startup_url)
            if args.startup_wait_seconds > 0:
                print(
                    f"startup pause active for {args.startup_wait_seconds}s on {args.startup_url}; "
                    "confirm session state in the browser window",
                    flush=True,
                )
                import time

                time.sleep(args.startup_wait_seconds)

        browser_user_agent = driver.execute_script("return navigator.userAgent")
        browser_cookies = driver.get_cookies()
        print(f"browser_user_agent={browser_user_agent}")
        print(f"browser_cookie_count={len(browser_cookies)}")

        jar = cookiejar_from_selenium(browser_cookies, domain_filter="ebay.")
        opener = build_opener(jar, browser_user_agent, args)
        emit_status(
            status_path,
            "fetching",
            query_id=query_row.get("query_id", ""),
            target_url=target_url,
            browser_cookie_count=len(browser_cookies),
        )
        html, final_url = fetch_with_session(opener, target_url, args.timeout_seconds)
    finally:
        driver.quit()

    output_path = Path(args.output_html)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(html, encoding="utf-8")

    items = parse_items_from_html(html)
    title = ""
    if "<title>" in html.lower():
        import re

        match = re.search(r"<title[^>]*>(.*?)</title>", html, flags=re.IGNORECASE | re.DOTALL)
        if match:
            title = match.group(1).strip()
    challenge = page_has_challenge(html, title, final_url) or looks_like_challenge(html, title, final_url)
    emit_status(
        status_path,
        "challenge_like" if challenge else "completed",
        query_id=query_row.get("query_id", ""),
        query_text=query_text,
        target_url=target_url,
        final_url=final_url,
        page_title=title,
        parsed_items=len(items),
        challenge_like=int(challenge),
        saved_html=str(output_path),
    )

    print(f"query_id={query_row.get('query_id', '')}")
    print(f"query_text={query_text}")
    print(f"target_url={target_url}")
    print(f"final_url={final_url}")
    print(f"page_title={title}")
    print(f"parsed_items={len(items)}")
    print(f"challenge_like={int(challenge)}")
    print(f"saved_html={output_path}")


if __name__ == "__main__":
    main()
