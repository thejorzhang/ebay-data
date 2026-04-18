from __future__ import annotations

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

DEFAULT_CHECKLIST_PATH = ""
DEFAULT_UPLOADS_DIR = str(REPO_ROOT / "data/uploads")
DEFAULT_APP_DB_PATH = str(REPO_ROOT / "data/app.db")
DEFAULT_CARDS_PATH = str(REPO_ROOT / "data/processed/cards.csv")
DEFAULT_CATALOG_PATH = str(REPO_ROOT / "data/processed/catalog.csv")
DEFAULT_QUERIES_PATH = str(REPO_ROOT / "data/processed/queries.csv")
DEFAULT_SCRAPE_STATE_PATH = str(REPO_ROOT / "data/processed/scrape_state.csv")
DEFAULT_RAW_OUTPUT_PATH = str(REPO_ROOT / "data/raw/ebay_raw_listings.csv")
DEFAULT_CLEAN_OUTPUT_PATH = str(REPO_ROOT / "data/processed/ebay_cleaned_comps.csv")
DEFAULT_REJECTS_OUTPUT_PATH = str(REPO_ROOT / "data/processed/ebay_rejected_rows.csv")
DEFAULT_HTTP_RUN_LOG_PATH = str(REPO_ROOT / "data/processed/scrape_run_log.csv")
DEFAULT_BROWSER_RUN_LOG_PATH = str(REPO_ROOT / "data/processed/scrape_run_log_browser.csv")
DEFAULT_SCRAPE_STATUS_JSON = str(REPO_ROOT / "data/processed/scrape_status.json")
DEFAULT_SCRAPE_CONSOLE_LOG = str(REPO_ROOT / "data/processed/scrape_console.log")
DEFAULT_SCRAPE_PID_PATH = str(REPO_ROOT / "data/processed/scrape.pid")
DEFAULT_SCRAPE_STOP_FILE = str(REPO_ROOT / "data/processed/scrape.stop")

DEFAULT_CHROME_BINARY = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
DEFAULT_CHROMEDRIVER = ""
DEFAULT_USER_DATA_DIR = str(Path.home() / ".chrome-scraper-profile")
DEFAULT_PROFILE_DIRECTORY = ""
DEFAULT_STARTUP_URL = "https://www.ebay.com/"
DEFAULT_STARTUP_WAIT_SECONDS = 15
DEFAULT_PAGE_LOAD_TIMEOUT_SECONDS = 45
DEFAULT_SETTLE_SECONDS = 1.2
DEFAULT_SELECTOR_WAIT_SECONDS = 6.0
DEFAULT_CHALLENGE_WAIT_SECONDS = 60

DEFAULT_LISTING_MODE = "both"
DEFAULT_SCRAPE_MODE = "http"
DEFAULT_LIMIT_QUERIES = 1
DEFAULT_MAX_PAGES = 1
DEFAULT_APPEND_EXISTING = True
DEFAULT_SINCE_LAST_SOLD_DATE = True
DEFAULT_CHECKPOINT_EVERY_QUERIES = 1
DEFAULT_HEADLESS = False

SUPPORTED_LISTING_MODES = ["both", "auction_only", "fixed_only"]
SUPPORTED_SCRAPE_MODES = ["http", "browser"]
