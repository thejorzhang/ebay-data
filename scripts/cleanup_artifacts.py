#!/usr/bin/env python3
from __future__ import annotations

import argparse
import csv
from datetime import datetime, timedelta, timezone
from pathlib import Path


def is_older_than(path: Path, max_age_days: int, now: datetime) -> bool:
    if max_age_days < 0:
        return False
    try:
        modified = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
    except FileNotFoundError:
        return False
    return modified < now - timedelta(days=max_age_days)


def remove_file(path: Path, dry_run: bool) -> bool:
    if not path.exists():
        return False
    if dry_run:
        print(f"would remove {path}")
        return True
    path.unlink()
    print(f"removed {path}")
    return True


def remove_matching_files(pattern: Path, max_age_days: int, dry_run: bool, now: datetime) -> int:
    removed = 0
    for path in sorted(pattern.parent.glob(pattern.name)):
        if path.is_file() and is_older_than(path, max_age_days, now):
            removed += 1 if remove_file(path, dry_run) else 0
    return removed


def trim_csv_to_last_n_rows(path: Path, keep_rows: int, dry_run: bool) -> tuple[int, int]:
    if keep_rows < 0 or not path.exists():
        return 0, 0

    with path.open("r", encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
        fieldnames = list(rows[0].keys()) if rows else []

    if len(rows) <= keep_rows:
        return 0, len(rows)

    trimmed_rows = rows[-keep_rows:] if keep_rows > 0 else []
    if dry_run:
        print(f"would trim {path} from {len(rows)} to {len(trimmed_rows)} rows")
        return len(rows) - len(trimmed_rows), len(trimmed_rows)

    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames or list(trimmed_rows[0].keys()))
        writer.writeheader()
        writer.writerows(trimmed_rows)

    print(f"trimmed {path} from {len(rows)} to {len(trimmed_rows)} rows")
    return len(rows) - len(trimmed_rows), len(trimmed_rows)


def remove_empty_dirs(path: Path, dry_run: bool) -> int:
    removed = 0
    current = path
    while current.exists() and current.is_dir():
        try:
            next(current.iterdir())
            break
        except StopIteration:
            if dry_run:
                print(f"would remove empty directory {current}")
            else:
                current.rmdir()
                print(f"removed empty directory {current}")
            removed += 1
            current = current.parent
    return removed


def main() -> None:
    parser = argparse.ArgumentParser(description="Clean up generated scrape artifacts and trim noisy logs")
    parser.add_argument("--root", default=".", help="Repo root directory")
    parser.add_argument(
        "--browser-debug-dir",
        default="data/raw/browser_debug",
        help="Browser debug artifact directory to prune",
    )
    parser.add_argument(
        "--browser-debug-max-age-days",
        type=int,
        default=14,
        help="Remove browser debug files older than this many days",
    )
    parser.add_argument(
        "--probe-glob",
        default="data/raw/*probe.csv",
        help="Glob for transient probe CSVs to prune",
    )
    parser.add_argument(
        "--probe-max-age-days",
        type=int,
        default=7,
        help="Remove probe CSVs older than this many days",
    )
    parser.add_argument(
        "--run-log",
        action="append",
        default=None,
        help="Run log CSV to trim to the last N rows; can be repeated",
    )
    parser.add_argument(
        "--keep-log-rows",
        type=int,
        default=5000,
        help="Keep only the last N rows in each run log",
    )
    parser.add_argument("--dry-run", action="store_true", help="Report actions without changing files")
    args = parser.parse_args()
    run_logs = args.run_log or ["data/processed/scrape_run_log.csv", "data/processed/scrape_run_log_browser.csv"]

    root = Path(args.root).resolve()
    now = datetime.now(timezone.utc)

    browser_debug_dir = root / args.browser_debug_dir
    probe_pattern = root / args.probe_glob

    removed_browser_debug_files = 0
    removed_browser_debug_dirs = 0
    if browser_debug_dir.exists():
        for path in sorted(browser_debug_dir.rglob("*")):
            if path.is_file() and is_older_than(path, args.browser_debug_max_age_days, now):
                removed_browser_debug_files += 1 if remove_file(path, args.dry_run) else 0
        if not args.dry_run:
            removed_browser_debug_dirs += remove_empty_dirs(browser_debug_dir, args.dry_run)

    removed_probes = remove_matching_files(probe_pattern, args.probe_max_age_days, args.dry_run, now)

    trimmed_rows = 0
    for rel_path in run_logs:
        log_path = root / rel_path
        removed, _ = trim_csv_to_last_n_rows(log_path, args.keep_log_rows, args.dry_run)
        trimmed_rows += removed

    ds_store_removed = 0
    for ds_store in [root / ".DS_Store", root / "data/.DS_Store"]:
        if ds_store.exists():
            ds_store_removed += 1 if remove_file(ds_store, args.dry_run) else 0

    print(
        "cleanup_summary "
        f"browser_debug_files_removed={removed_browser_debug_files} "
        f"browser_debug_dirs_removed={removed_browser_debug_dirs} "
        f"probe_files_removed={removed_probes} "
        f"log_rows_trimmed={trimmed_rows} "
        f"ds_store_removed={ds_store_removed}"
    )


if __name__ == "__main__":
    main()
