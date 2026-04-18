from __future__ import annotations

import csv
import json
import os
import shlex
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Iterable

from dashboard.config import (
    DEFAULT_APP_DB_PATH,
    DEFAULT_BROWSER_RUN_LOG_PATH,
    DEFAULT_HTTP_RUN_LOG_PATH,
    DEFAULT_SCRAPE_CONSOLE_LOG,
    DEFAULT_SCRAPE_PID_PATH,
    DEFAULT_SCRAPE_STATUS_JSON,
    DEFAULT_SCRAPE_STOP_FILE,
    REPO_ROOT,
)


OutputCallback = Callable[[str, str], None]


@dataclass
class CommandResult:
    command: list[str]
    returncode: int
    output: str
    started_at_utc: str
    finished_at_utc: str


@dataclass
class FileSummary:
    path: Path
    exists: bool
    size_bytes: int
    modified_at_utc: str
    row_count: int | None


def _python_script(script_name: str, *args: str) -> list[str]:
    return [sys.executable, "-u", str(REPO_ROOT / script_name), *args]


def run_command(command: list[str], cwd: Path | None = None, on_output: OutputCallback | None = None) -> CommandResult:
    started = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    env = os.environ.copy()
    env["PYTHONUNBUFFERED"] = "1"
    proc = subprocess.Popen(
        command,
        cwd=str(cwd or REPO_ROOT),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
        env=env,
    )

    collected: list[str] = []
    assert proc.stdout is not None
    for line in iter(proc.stdout.readline, ""):
        collected.append(line)
        if on_output is not None:
            on_output(line, "".join(collected))
    proc.wait()
    finished = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    return CommandResult(command=command, returncode=proc.returncode, output="".join(collected), started_at_utc=started, finished_at_utc=finished)


def build_extract_cards_command(checklist_path: str, cards_output: str) -> list[str]:
    return _python_script(
        "scripts/extract_checklist.py",
        "--input",
        checklist_path,
        "--output",
        cards_output,
    )


def build_generate_queries_command(cards_path: str, queries_output: str) -> list[str]:
    return _python_script(
        "scripts/generate_queries.py",
        "--cards",
        cards_path,
        "--output",
        queries_output,
    )


def build_generate_queries_from_catalog_command(db_path: str, queries_output: str) -> list[str]:
    return _python_script(
        "scripts/generate_queries.py",
        "--db",
        db_path,
        "--output",
        queries_output,
    )


def build_sync_catalog_command(
    *,
    cards_path: str,
    db_path: str,
    catalog_export_path: str,
    category: str,
    sport_or_game: str,
    year: str,
    brand: str,
    set_text: str,
    source_checklist: str,
) -> list[str]:
    return _python_script(
        "scripts/sync_catalog.py",
        "--cards",
        cards_path,
        "--db",
        db_path,
        "--catalog",
        catalog_export_path,
        "--category",
        category,
        "--sport-or-game",
        sport_or_game,
        "--year",
        year,
        "--brand",
        brand,
        "--set-text",
        set_text,
        "--source-checklist",
        source_checklist,
    )


def build_scrape_state_command(*, raw_path: str, db_path: str, state_export_path: str) -> list[str]:
    command = _python_script(
        "scripts/build_scrape_state.py",
        "--db",
        db_path,
        "--state",
        state_export_path,
    )
    if raw_path:
        command.extend(["--raw", raw_path])
    return command


def build_scrape_command(
    *,
    scrape_mode: str,
    db_path: str,
    queries_path: str,
    raw_output_path: str,
    run_log_path: str,
    limit_queries: int,
    max_pages: int,
    listing_mode: str,
    append_existing: bool,
    since_last_sold_date: bool = False,
    checkpoint_every_queries: int = 0,
    status_json: str = "",
    stop_file: str = "",
    chromedriver: str = "",
    chrome_binary: str = "",
    user_data_dir: str = "",
    profile_directory: str = "",
    headless: bool = False,
    startup_url: str = "",
    startup_wait_seconds: int = 0,
    page_load_timeout_seconds: int = 45,
    settle_seconds: float = 1.2,
    selector_wait_seconds: float = 6.0,
    challenge_wait_seconds: int = 60,
) -> list[str]:
    if scrape_mode == "browser":
        command = _python_script(
            "scripts/scrape_ebay_sold_browser.py",
            "--queries",
            queries_path,
            "--output",
            raw_output_path,
            "--run-log",
            run_log_path,
            "--max-pages",
            str(max_pages),
            "--listing-mode",
            listing_mode,
            "--chromedriver",
            chromedriver,
            "--chrome-binary",
            chrome_binary,
            "--user-data-dir",
            user_data_dir,
            "--profile-directory",
            profile_directory,
            "--page-load-timeout-seconds",
            str(page_load_timeout_seconds),
            "--settle-seconds",
            str(settle_seconds),
            "--selector-wait-seconds",
            str(selector_wait_seconds),
            "--challenge-wait-seconds",
            str(challenge_wait_seconds),
            "--startup-url",
            startup_url or "",
            "--startup-wait-seconds",
            str(startup_wait_seconds),
        )
        if status_json:
            command.extend(["--status-json", status_json])
        if stop_file:
            command.extend(["--stop-file", stop_file])
        if headless:
            command.append("--headless")
        if append_existing:
            command.append("--append-existing")
        if since_last_sold_date:
            command.append("--since-last-sold-date")
        if limit_queries > 0:
            command.extend(["--limit-queries", str(limit_queries)])
        if checkpoint_every_queries > 0:
            command.extend(["--checkpoint-every-queries", str(checkpoint_every_queries)])
        return command

    command = _python_script(
        "scripts/scrape_ebay_sold.py",
        "--db",
        db_path,
        "--output",
        raw_output_path,
        "--run-log",
        run_log_path or DEFAULT_HTTP_RUN_LOG_PATH,
        "--max-pages",
        str(max_pages),
        "--listing-mode",
        listing_mode,
    )
    if queries_path:
        command.extend(["--queries", queries_path])
    if status_json:
        command.extend(["--status-json", status_json])
    if stop_file:
        command.extend(["--stop-file", stop_file])
    if append_existing:
        command.append("--append-existing")
    if since_last_sold_date:
        command.append("--since-last-sold-date")
    if limit_queries > 0:
        command.extend(["--limit-queries", str(limit_queries)])
    if checkpoint_every_queries > 0:
        command.extend(["--checkpoint-every-queries", str(checkpoint_every_queries)])
    return command


def build_process_command(
    *,
    db_path: str,
    raw_input_path: str,
    clean_output_path: str,
    rejects_output_path: str,
    listing_mode: str,
) -> list[str]:
    command = _python_script(
        "scripts/process_raw_listings.py",
        "--db",
        db_path,
    )
    if raw_input_path:
        command.extend(["--input", raw_input_path])
    if clean_output_path:
        command.extend(["--output", clean_output_path])
    if rejects_output_path:
        command.extend(["--rejects-output", rejects_output_path])
    if listing_mode != "both":
        command.extend(["--listing-mode", listing_mode])
    return command


def _file_modified_utc(path: Path) -> str:
    ts = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc).replace(microsecond=0)
    return ts.isoformat()


def count_csv_rows(path: Path, max_bytes: int = 20_000_000) -> int | None:
    if not path.exists() or path.stat().st_size > max_bytes:
        return None
    with path.open("r", encoding="utf-8", newline="") as f:
        return sum(1 for _ in csv.DictReader(f))


def summarize_file(path_str: str, max_bytes_for_count: int = 20_000_000) -> FileSummary:
    path = Path(path_str)
    if not path.exists():
        return FileSummary(path=path, exists=False, size_bytes=0, modified_at_utc="", row_count=None)
    return FileSummary(
        path=path,
        exists=True,
        size_bytes=path.stat().st_size,
        modified_at_utc=_file_modified_utc(path),
        row_count=count_csv_rows(path, max_bytes=max_bytes_for_count),
    )


def read_last_csv_row(path_str: str) -> dict[str, str]:
    path = Path(path_str)
    if not path.exists() or path.stat().st_size == 0:
        return {}
    with path.open("r", encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    return rows[-1] if rows else {}


def read_json_file(path_str: str) -> dict[str, object]:
    path = Path(path_str)
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def read_text_tail(path_str: str, max_chars: int = 20000) -> str:
    path = Path(path_str)
    if not path.exists():
        return ""
    text = path.read_text(encoding="utf-8", errors="ignore")
    return text[-max_chars:] if len(text) > max_chars else text


def start_background_command(
    command: list[str],
    *,
    log_path: str = DEFAULT_SCRAPE_CONSOLE_LOG,
    pid_path: str = DEFAULT_SCRAPE_PID_PATH,
    stop_file: str = DEFAULT_SCRAPE_STOP_FILE,
    cwd: Path | None = None,
) -> int:
    Path(log_path).parent.mkdir(parents=True, exist_ok=True)
    Path(pid_path).parent.mkdir(parents=True, exist_ok=True)
    stop_path = Path(stop_file)
    if stop_path.exists():
        stop_path.unlink()
    with Path(log_path).open("w", encoding="utf-8") as log_file:
        proc = subprocess.Popen(
            command,
            cwd=str(cwd or REPO_ROOT),
            stdout=log_file,
            stderr=subprocess.STDOUT,
            text=True,
            env={**os.environ, "PYTHONUNBUFFERED": "1"},
            start_new_session=True,
        )
    Path(pid_path).write_text(str(proc.pid), encoding="utf-8")
    return proc.pid


def read_pid(pid_path: str = DEFAULT_SCRAPE_PID_PATH) -> int | None:
    path = Path(pid_path)
    if not path.exists():
        return None
    try:
        return int(path.read_text(encoding="utf-8").strip())
    except Exception:  # noqa: BLE001
        return None


def is_pid_running(pid: int | None) -> bool:
    if not pid:
        return False
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def request_stop(stop_file: str = DEFAULT_SCRAPE_STOP_FILE) -> None:
    path = Path(stop_file)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("stop_requested=1\n", encoding="utf-8")


def cleanup_runtime_files(
    *,
    pid_path: str = DEFAULT_SCRAPE_PID_PATH,
    stop_file: str = DEFAULT_SCRAPE_STOP_FILE,
) -> None:
    for path_str in (pid_path, stop_file):
        path = Path(path_str)
        if path.exists():
            path.unlink()


def summarise_default_outputs() -> dict[str, FileSummary]:
    from dashboard.config import (
        DEFAULT_APP_DB_PATH,
        DEFAULT_BROWSER_RUN_LOG_PATH,
        DEFAULT_CARDS_PATH,
        DEFAULT_CATALOG_PATH,
        DEFAULT_CLEAN_OUTPUT_PATH,
        DEFAULT_HTTP_RUN_LOG_PATH,
        DEFAULT_QUERIES_PATH,
        DEFAULT_RAW_OUTPUT_PATH,
        DEFAULT_SCRAPE_STATE_PATH,
    )

    return {
        "app_db": summarize_file(DEFAULT_APP_DB_PATH),
        "cards": summarize_file(DEFAULT_CARDS_PATH),
        "catalog": summarize_file(DEFAULT_CATALOG_PATH),
        "queries": summarize_file(DEFAULT_QUERIES_PATH),
        "raw": summarize_file(DEFAULT_RAW_OUTPUT_PATH),
        "clean": summarize_file(DEFAULT_CLEAN_OUTPUT_PATH),
        "scrape_state": summarize_file(DEFAULT_SCRAPE_STATE_PATH),
        "http_run_log": summarize_file(DEFAULT_HTTP_RUN_LOG_PATH),
        "browser_run_log": summarize_file(DEFAULT_BROWSER_RUN_LOG_PATH),
    }


def render_command(command: Iterable[str]) -> str:
    return " ".join(shlex.quote(part) for part in command)
