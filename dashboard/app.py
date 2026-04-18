from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

try:
    import streamlit as st
except ModuleNotFoundError as exc:  # pragma: no cover
    raise SystemExit(
        "Streamlit is not installed in this environment. Install it with `pip install streamlit` "
        "and then run `streamlit run dashboard/app.py`."
    ) from exc

from dashboard.config import (
    DEFAULT_APPEND_EXISTING,
    DEFAULT_APP_DB_PATH,
    DEFAULT_BROWSER_RUN_LOG_PATH,
    DEFAULT_CARDS_PATH,
    DEFAULT_CATALOG_PATH,
    DEFAULT_CHALLENGE_WAIT_SECONDS,
    DEFAULT_CHECKPOINT_EVERY_QUERIES,
    DEFAULT_CHROME_BINARY,
    DEFAULT_CHROMEDRIVER,
    DEFAULT_CHECKLIST_PATH,
    DEFAULT_CLEAN_OUTPUT_PATH,
    DEFAULT_HEADLESS,
    DEFAULT_HTTP_RUN_LOG_PATH,
    DEFAULT_LIMIT_QUERIES,
    DEFAULT_LISTING_MODE,
    DEFAULT_MAX_PAGES,
    DEFAULT_PROFILE_DIRECTORY,
    DEFAULT_QUERIES_PATH,
    DEFAULT_RAW_OUTPUT_PATH,
    DEFAULT_REJECTS_OUTPUT_PATH,
    DEFAULT_SCRAPE_CONSOLE_LOG,
    DEFAULT_SCRAPE_MODE,
    DEFAULT_SCRAPE_PID_PATH,
    DEFAULT_SCRAPE_STATE_PATH,
    DEFAULT_SCRAPE_STATUS_JSON,
    DEFAULT_SCRAPE_STOP_FILE,
    DEFAULT_SELECTOR_WAIT_SECONDS,
    DEFAULT_SINCE_LAST_SOLD_DATE,
    DEFAULT_STARTUP_URL,
    DEFAULT_STARTUP_WAIT_SECONDS,
    DEFAULT_UPLOADS_DIR,
    DEFAULT_USER_DATA_DIR,
    SUPPORTED_LISTING_MODES,
    SUPPORTED_SCRAPE_MODES,
)
from dashboard.jobs import (
    build_extract_cards_command,
    build_generate_queries_command,
    build_generate_queries_from_catalog_command,
    build_process_command,
    build_scrape_command,
    build_scrape_state_command,
    build_sync_catalog_command,
    cleanup_runtime_files,
    is_pid_running,
    read_json_file,
    render_command,
    read_pid,
    read_text_tail,
    request_stop,
    run_command,
    read_last_csv_row,
    start_background_command,
    summarise_default_outputs,
)


def init_state() -> None:
    defaults = {
        "checklist_path": DEFAULT_CHECKLIST_PATH,
        "app_db_path": DEFAULT_APP_DB_PATH,
        "cards_output_path": DEFAULT_CARDS_PATH,
        "catalog_path": DEFAULT_CATALOG_PATH,
        "queries_path": DEFAULT_QUERIES_PATH,
        "scrape_state_path": DEFAULT_SCRAPE_STATE_PATH,
        "raw_output_path": DEFAULT_RAW_OUTPUT_PATH,
        "clean_output_path": DEFAULT_CLEAN_OUTPUT_PATH,
        "rejects_output_path": DEFAULT_REJECTS_OUTPUT_PATH,
        "catalog_category": "sports",
        "catalog_sport_or_game": "nba",
        "catalog_year": "2025",
        "catalog_brand": "Topps",
        "catalog_set_text": "topps chrome",
        "scrape_mode": DEFAULT_SCRAPE_MODE,
        "limit_queries": DEFAULT_LIMIT_QUERIES,
        "max_pages": DEFAULT_MAX_PAGES,
        "listing_mode": DEFAULT_LISTING_MODE,
        "append_existing": DEFAULT_APPEND_EXISTING,
        "since_last_sold_date": DEFAULT_SINCE_LAST_SOLD_DATE,
        "checkpoint_every_queries": DEFAULT_CHECKPOINT_EVERY_QUERIES,
        "chrome_binary": DEFAULT_CHROME_BINARY,
        "chromedriver": DEFAULT_CHROMEDRIVER,
        "user_data_dir": DEFAULT_USER_DATA_DIR,
        "profile_directory": DEFAULT_PROFILE_DIRECTORY,
        "headless": DEFAULT_HEADLESS,
        "startup_url": DEFAULT_STARTUP_URL,
        "startup_wait_seconds": DEFAULT_STARTUP_WAIT_SECONDS,
        "page_load_timeout_seconds": 45,
        "settle_seconds": 1.2,
        "selector_wait_seconds": DEFAULT_SELECTOR_WAIT_SECONDS,
        "challenge_wait_seconds": DEFAULT_CHALLENGE_WAIT_SECONDS,
    }
    for key, value in defaults.items():
        st.session_state.setdefault(key, value)
    st.session_state.setdefault("last_output", "")
    st.session_state.setdefault("last_command", "")
    st.session_state.setdefault("last_label", "")
    st.session_state.setdefault("last_exit_code", None)


def css() -> None:
    st.markdown(
        """
        <style>
          .block-container {
            padding-top: 2rem;
            padding-bottom: 2rem;
          }
          .dashboard-shell {
            border: 1px solid rgba(255,255,255,0.08);
            border-radius: 18px;
            padding: 1rem 1.25rem;
            background: linear-gradient(180deg, rgba(20,24,32,0.92), rgba(10,12,18,0.96));
            box-shadow: 0 16px 40px rgba(0,0,0,0.25);
          }
          .hero-title {
            font-size: 2.1rem;
            font-weight: 800;
            letter-spacing: -0.04em;
            margin-bottom: 0.25rem;
          }
          .hero-subtitle {
            color: rgba(255,255,255,0.72);
            margin-bottom: 1rem;
          }
          .muted {
            color: rgba(255,255,255,0.6);
          }
        </style>
        """,
        unsafe_allow_html=True,
    )


def fmt_size(size_bytes: int) -> str:
    units = ["B", "KB", "MB", "GB"]
    size = float(size_bytes)
    for unit in units:
        if size < 1024.0 or unit == units[-1]:
            return f"{size:.1f} {unit}" if unit != "B" else f"{int(size)} B"
        size /= 1024.0
    return f"{size_bytes} B"


def save_uploaded_checklist(uploaded_file) -> Path:
    uploads_dir = Path(DEFAULT_UPLOADS_DIR)
    uploads_dir.mkdir(parents=True, exist_ok=True)
    safe_name = Path(uploaded_file.name).name or "uploaded_checklist.xlsx"
    target = uploads_dir / safe_name
    target.write_bytes(uploaded_file.getbuffer())
    return target


def render_metrics() -> None:
    summaries = summarise_default_outputs()
    cols = st.columns(8)
    labels = [
        ("DB", summaries["app_db"]),
        ("Cards", summaries["cards"]),
        ("Catalog", summaries["catalog"]),
        ("Queries", summaries["queries"]),
        ("Raw", summaries["raw"]),
        ("Clean", summaries["clean"]),
        ("State", summaries["scrape_state"]),
        ("HTTP log", summaries["http_run_log"]),
    ]
    for col, (label, summary) in zip(cols, labels):
        with col:
            st.metric(
                label,
                summary.row_count if summary.row_count is not None else "n/a",
                delta=f"{fmt_size(summary.size_bytes)}",
            )
            if summary.exists:
                st.caption(summary.modified_at_utc)
            else:
                st.caption("missing")


def scrape_runtime() -> tuple[bool, int | None, dict[str, object], str]:
    pid = read_pid(DEFAULT_SCRAPE_PID_PATH)
    running = is_pid_running(pid)
    status = read_json_file(DEFAULT_SCRAPE_STATUS_JSON)
    log_tail = read_text_tail(DEFAULT_SCRAPE_CONSOLE_LOG)
    if not running and pid is not None:
        cleanup_runtime_files(pid_path=DEFAULT_SCRAPE_PID_PATH, stop_file=DEFAULT_SCRAPE_STOP_FILE)
    return running, pid, status, log_tail


def run_step(label: str, command: list[str]) -> None:
    output_box = st.empty()
    status_box = st.empty()
    status_box.info(f"Running {label}...")

    def on_output(_: str, full_output: str) -> None:
        st.session_state["last_output"] = full_output
        output_box.code(full_output[-20_000:] if len(full_output) > 20_000 else full_output)

    result = run_command(command, on_output=on_output)
    st.session_state["last_output"] = result.output
    st.session_state["last_command"] = render_command(result.command)
    st.session_state["last_label"] = label
    st.session_state["last_exit_code"] = result.returncode

    if result.returncode == 0:
        status_box.success(f"{label} finished successfully")
    else:
        status_box.error(f"{label} failed with exit code {result.returncode}")


def main() -> None:
    st.set_page_config(page_title="Chrome Analysis Dashboard", layout="wide")
    init_state()
    css()

    st.markdown('<div class="dashboard-shell">', unsafe_allow_html=True)
    st.markdown('<div class="hero-title">Chrome Analysis Dashboard</div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="hero-subtitle">A button-driven launcher for extract, query generation, scrape, and processing.</div>',
        unsafe_allow_html=True,
    )
    st.caption("Start small, watch the logs, and keep browser-mode runs pointed at a dedicated profile directory.")

    render_metrics()

    st.divider()
    st.subheader("Paths")
    path_col1, path_col2 = st.columns(2)
    with path_col1:
        uploaded_checklist = st.file_uploader(
            "Upload checklist workbook",
            type=["xlsx"],
            accept_multiple_files=False,
            help="Upload a new checklist workbook and the dashboard will save it locally for Extract Cards.",
        )
        if uploaded_checklist is not None:
            saved_path = save_uploaded_checklist(uploaded_checklist)
            st.session_state["checklist_path"] = str(saved_path)
            st.caption(f"Uploaded to {saved_path}")
        st.session_state["checklist_path"] = st.text_input(
            "Checklist workbook path",
            value=st.session_state["checklist_path"],
            placeholder="/path/to/checklist.xlsx",
        )
        st.session_state["cards_output_path"] = st.text_input(
            "Cards CSV",
            value=st.session_state["cards_output_path"],
        )
        st.session_state["app_db_path"] = st.text_input(
            "SQLite DB",
            value=st.session_state["app_db_path"],
        )
        st.session_state["catalog_path"] = st.text_input(
            "Catalog CSV",
            value=st.session_state["catalog_path"],
        )
        st.session_state["queries_path"] = st.text_input(
            "Queries CSV",
            value=st.session_state["queries_path"],
        )
    with path_col2:
        st.session_state["scrape_state_path"] = st.text_input(
            "Scrape state CSV",
            value=st.session_state["scrape_state_path"],
        )
        st.session_state["raw_output_path"] = st.text_input(
            "Raw listings CSV",
            value=st.session_state["raw_output_path"],
        )
        st.session_state["clean_output_path"] = st.text_input(
            "Clean comps CSV",
            value=st.session_state["clean_output_path"],
        )
        st.session_state["rejects_output_path"] = st.text_input(
            "Rejects CSV",
            value=st.session_state["rejects_output_path"],
        )

    with st.expander("Catalog Settings", expanded=False):
        cat1, cat2, cat3 = st.columns(3)
        with cat1:
            st.session_state["catalog_category"] = st.text_input(
                "Category",
                value=st.session_state["catalog_category"],
            )
            st.session_state["catalog_sport_or_game"] = st.text_input(
                "Sport or game",
                value=st.session_state["catalog_sport_or_game"],
            )
        with cat2:
            st.session_state["catalog_year"] = st.text_input(
                "Year",
                value=st.session_state["catalog_year"],
            )
            st.session_state["catalog_brand"] = st.text_input(
                "Brand",
                value=st.session_state["catalog_brand"],
            )
        with cat3:
            st.session_state["catalog_set_text"] = st.text_input(
                "Set text for queries",
                value=st.session_state["catalog_set_text"],
            )

    st.divider()
    st.subheader("Scrape Controls")
    ctrl_col1, ctrl_col2, ctrl_col3 = st.columns(3)
    with ctrl_col1:
        st.session_state["scrape_mode"] = st.radio(
            "Scrape mode",
            SUPPORTED_SCRAPE_MODES,
            index=SUPPORTED_SCRAPE_MODES.index(st.session_state["scrape_mode"]),
            horizontal=True,
        )
        st.session_state["listing_mode"] = st.selectbox(
            "Listing mode",
            SUPPORTED_LISTING_MODES,
            index=SUPPORTED_LISTING_MODES.index(st.session_state["listing_mode"]),
        )
        st.session_state["append_existing"] = st.checkbox(
            "Append existing raw rows",
            value=bool(st.session_state["append_existing"]),
        )
        st.session_state["since_last_sold_date"] = st.checkbox(
            "Only add newer sales per card/query",
            value=bool(st.session_state["since_last_sold_date"]),
        )
    with ctrl_col2:
        st.session_state["limit_queries"] = st.number_input(
            "Limit queries",
            min_value=0,
            value=int(st.session_state["limit_queries"]),
            step=1,
            help="0 means run every enabled query.",
        )
        st.session_state["max_pages"] = st.number_input(
            "Max pages per query",
            min_value=0,
            value=int(st.session_state["max_pages"]),
            step=1,
            help="0 means no page cap.",
        )
        st.session_state["headless"] = st.checkbox(
            "Headless browser",
            value=bool(st.session_state["headless"]),
        )
        st.session_state["checkpoint_every_queries"] = st.number_input(
            "Checkpoint every queries",
            min_value=0,
            value=int(st.session_state["checkpoint_every_queries"]),
            step=1,
            help="0 writes only at the end. 1 is safest for preserving progress.",
        )
    with ctrl_col3:
        st.session_state["startup_url"] = st.text_input(
            "Browser startup URL",
            value=st.session_state["startup_url"],
        )
        st.session_state["startup_wait_seconds"] = st.number_input(
            "Browser startup wait seconds",
            min_value=0,
            value=int(st.session_state["startup_wait_seconds"]),
            step=1,
        )

    with st.expander("Browser settings", expanded=st.session_state["scrape_mode"] == "browser"):
        b1, b2 = st.columns(2)
        with b1:
            st.session_state["chrome_binary"] = st.text_input(
                "Chrome binary",
                value=st.session_state["chrome_binary"],
            )
            st.session_state["chromedriver"] = st.text_input(
                "Chromedriver path",
                value=st.session_state["chromedriver"],
            )
        with b2:
            st.session_state["user_data_dir"] = st.text_input(
                "User data dir",
                value=st.session_state["user_data_dir"],
                help="Use a dedicated scraper profile directory to avoid locking your normal Chrome profile.",
            )
            st.session_state["profile_directory"] = st.text_input(
                "Profile directory",
                value=st.session_state["profile_directory"],
                help="Leave blank to skip the profile-directory flag entirely.",
            )

    with st.expander("Advanced scrape timing", expanded=False):
        t1, t2, t3 = st.columns(3)
        with t1:
            st.session_state["page_load_timeout_seconds"] = st.number_input(
                "Page load timeout",
                min_value=5,
                value=int(st.session_state["page_load_timeout_seconds"]),
                step=1,
            )
            st.session_state["settle_seconds"] = st.number_input(
                "Settle seconds",
                min_value=0.0,
                value=float(st.session_state["settle_seconds"]),
                step=0.1,
            )
        with t2:
            st.session_state["selector_wait_seconds"] = st.number_input(
                "Selector wait seconds",
                min_value=0.0,
                value=float(st.session_state["selector_wait_seconds"]),
                step=0.5,
            )
            st.session_state["challenge_wait_seconds"] = st.number_input(
                "Challenge wait seconds",
                min_value=0,
                value=int(st.session_state["challenge_wait_seconds"]),
                step=1,
            )

    st.divider()
    st.subheader("Actions")
    running, pid, scrape_status, scrape_log_tail = scrape_runtime()
    action_cols = st.columns(6)
    with action_cols[0]:
        if st.button("Extract Cards", use_container_width=True):
            if not st.session_state["checklist_path"]:
                st.error("Set a checklist workbook path first.")
            else:
                command = build_extract_cards_command(
                    st.session_state["checklist_path"],
                    st.session_state["cards_output_path"],
                )
                run_step("Extract Cards", command)
    with action_cols[1]:
        if st.button("Sync Catalog", use_container_width=True):
            command = build_sync_catalog_command(
                cards_path=st.session_state["cards_output_path"],
                db_path=st.session_state["app_db_path"],
                catalog_export_path=st.session_state["catalog_path"],
                category=st.session_state["catalog_category"],
                sport_or_game=st.session_state["catalog_sport_or_game"],
                year=st.session_state["catalog_year"],
                brand=st.session_state["catalog_brand"],
                set_text=st.session_state["catalog_set_text"],
                source_checklist=Path(st.session_state["checklist_path"]).name if st.session_state["checklist_path"] else "",
            )
            run_step("Sync Catalog", command)
    with action_cols[2]:
        if st.button("Generate Queries", use_container_width=True):
            command = build_generate_queries_from_catalog_command(
                st.session_state["app_db_path"],
                st.session_state["queries_path"],
            )
            run_step("Generate Queries", command)
    with action_cols[3]:
        if st.button("Refresh State", use_container_width=True):
            command = build_scrape_state_command(
                raw_path=st.session_state["raw_output_path"],
                db_path=st.session_state["app_db_path"],
                state_export_path=st.session_state["scrape_state_path"],
            )
            run_step("Refresh State", command)
    with action_cols[4]:
        if not running and st.button("Start Scrape", use_container_width=True):
            run_log_path = DEFAULT_BROWSER_RUN_LOG_PATH if st.session_state["scrape_mode"] == "browser" else DEFAULT_HTTP_RUN_LOG_PATH
            command = build_scrape_command(
                scrape_mode=st.session_state["scrape_mode"],
                db_path=st.session_state["app_db_path"],
                queries_path=st.session_state["queries_path"],
                raw_output_path=st.session_state["raw_output_path"],
                run_log_path=run_log_path,
                limit_queries=int(st.session_state["limit_queries"]),
                max_pages=int(st.session_state["max_pages"]),
                listing_mode=st.session_state["listing_mode"],
                append_existing=bool(st.session_state["append_existing"]),
                since_last_sold_date=bool(st.session_state["since_last_sold_date"]),
                checkpoint_every_queries=int(st.session_state["checkpoint_every_queries"]),
                status_json=DEFAULT_SCRAPE_STATUS_JSON,
                stop_file=DEFAULT_SCRAPE_STOP_FILE,
                chromedriver=st.session_state["chromedriver"],
                chrome_binary=st.session_state["chrome_binary"],
                user_data_dir=st.session_state["user_data_dir"],
                profile_directory=st.session_state["profile_directory"],
                headless=bool(st.session_state["headless"]),
                startup_url=st.session_state["startup_url"],
                startup_wait_seconds=int(st.session_state["startup_wait_seconds"]),
                page_load_timeout_seconds=int(st.session_state["page_load_timeout_seconds"]),
                settle_seconds=float(st.session_state["settle_seconds"]),
                selector_wait_seconds=float(st.session_state["selector_wait_seconds"]),
                challenge_wait_seconds=int(st.session_state["challenge_wait_seconds"]),
            )
            pid = start_background_command(command)
            st.session_state["last_command"] = render_command(command)
            st.session_state["last_label"] = "Start Scrape"
            st.session_state["last_exit_code"] = None
            st.success(f"Scrape started in background (pid {pid}).")
        elif running:
            st.button("Start Scrape", use_container_width=True, disabled=True)
    with action_cols[5]:
        if running:
            if st.button("Stop Scrape", use_container_width=True):
                request_stop(DEFAULT_SCRAPE_STOP_FILE)
                st.warning("Stop requested. The scraper will finish its current safe checkpoint and write partial results.")
        elif st.button("Process Results", use_container_width=True):
            command = build_process_command(
                db_path=st.session_state["app_db_path"],
                raw_input_path=st.session_state["raw_output_path"],
                clean_output_path=st.session_state["clean_output_path"],
                rejects_output_path=st.session_state["rejects_output_path"],
                listing_mode=st.session_state["listing_mode"],
            )
            run_step("Process Results", command)

    st.divider()
    st.subheader("Scrape Runtime")
    runtime_cols = st.columns([1, 1, 1, 1])
    runtime_cols[0].metric("Scrape state", "running" if running else str(scrape_status.get("state", "idle")))
    runtime_cols[1].metric("PID", pid or "n/a")
    runtime_cols[2].metric("Current query", scrape_status.get("current_query_index", "n/a"))
    runtime_cols[3].metric("Rows this run", scrape_status.get("rows_after_dedupe_this_run", "n/a"))
    if st.button("Refresh Status", use_container_width=False):
        st.rerun()
    st.json(scrape_status or {"state": "idle"})

    st.divider()
    st.subheader("Latest Output")
    last_log = scrape_log_tail or st.session_state.get("last_output", "")
    if st.session_state.get("last_command"):
        st.code(st.session_state["last_command"], language="bash")
    if st.session_state.get("last_label"):
        exit_code = st.session_state.get("last_exit_code")
        st.caption(f"Last action: {st.session_state['last_label']} | exit code: {exit_code}")
    st.text_area("Live output", value=last_log, height=280)

    st.divider()
    st.subheader("Run Log Snapshot")
    run_cols = st.columns(2)
    with run_cols[0]:
        http_row = read_last_csv_row(DEFAULT_HTTP_RUN_LOG_PATH)
        st.markdown("**HTTP run log**")
        st.json(http_row or {"status": "no runs yet"})
    with run_cols[1]:
        browser_row = read_last_csv_row(DEFAULT_BROWSER_RUN_LOG_PATH)
        st.markdown("**Browser run log**")
        st.json(browser_row or {"status": "no runs yet"})

    st.markdown("</div>", unsafe_allow_html=True)


if __name__ == "__main__":
    main()
