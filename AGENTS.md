# Agent Assignments

This repo is split into three working lanes so UI work, scraper work, and repo hygiene do not step on each other.

## Dashboard Agent

Purpose: provide a simple local dashboard where the user can start and monitor the pipeline with button presses.

Owns:
- `dashboard/`
- dashboard launch command and app wiring
- job orchestration for extract, query generation, scrape, and process steps
- status views for latest run outputs

Responsibilities:
- Add a lightweight local UI, preferably Streamlit for v1
- Expose buttons for `Generate Queries`, `Run Scrape`, and `Process Results`
- Surface stdout/stderr and current run state clearly
- Read scraper status artifacts, but do not own scraper internals

First build slice:
- `dashboard/app.py`
- `dashboard/jobs.py`
- `dashboard/config.py`

## Scraper Agent

Purpose: own scraper execution, run safety, speed tuning, and challenge-page handling.

Owns:
- `scripts/scrape_ebay_sold.py`
- `scripts/scrape_ebay_sold_browser.py`
- `scripts/hybrid_session_probe.py`
- scraper run-state artifacts such as `run_status.json`

Responsibilities:
- Manage browser vs HTTP scrape mode
- Improve handling for challenge pages, retries, timeouts, and checkpointing
- Expose machine-readable run state for the dashboard
- Validate Chrome, Selenium, Chromedriver, and profile configuration before a run
- Keep raw scrape correctness separate from downstream processing logic

First build slice:
- add a thin controller/status layer for scrape runs
- add better preflight checks for browser mode
- add clearer challenge-state reporting

## Repo Hygiene Agent

Purpose: keep generated artifacts, logs, and debug output from bloating the repo and slowing down Codex.

Owns:
- `.gitignore`
- `data/raw/`
- `data/processed/scrape_run_log.csv`
- `data/processed/scrape_run_log_browser.csv`
- cleanup and retention tooling

Responsibilities:
- Keep debug artifacts and probe outputs out of git by default
- Rotate or trim append-only run logs
- Separate real fixtures from live scrape outputs
- Prevent context ballooning from browser debug dumps and raw CSV growth

First build slice:
- add ignore rules for scrape artifacts and browser debug output
- add a cleanup script for old debug files and oversized logs
- define which small fixtures, if any, should stay versioned

## Working Order

1. Scraper Agent: make challenge handling and run state dashboard-friendly.
2. Dashboard Agent: add the first one-page UI on top of that controller.
3. Repo Hygiene Agent: add retention rules so runtime artifacts stay lean.
