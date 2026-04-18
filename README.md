# Chrome Analysis

This workspace is now organized around a SQLite-backed scrape pipeline:

1. Extract cards from the checklist workbook
2. Sync them into the catalog and generate reusable queries
3. Scrape broad raw listing rows, then process them offline

The routine state now lives in `data/app.db`, so CSVs are optional exports rather than the primary store.

## Scripts

- `scripts/extract_checklist.py`: create checklist-derived `cards.csv` from the workbook
- `scripts/sync_catalog.py`: merge checklist-derived cards into the SQLite catalog and optionally export `catalog.csv`
- `scripts/generate_queries.py`: populate the SQLite `queries` table and optionally export `queries.csv`
- `scripts/scrape_ebay_sold.py`: scrape raw sold-listing rows into SQLite `raw_listings` and optionally export `ebay_raw_listings.csv`
- `scripts/process_raw_listings.py`: filter, classify, and dedupe raw rows into SQLite `processed_listings` / `rejected_listings` and optional CSV exports
- `scripts/build_scrape_state.py`: rebuild or refresh SQLite `scrape_state` from stored raw rows and optionally export `scrape_state.csv`

## Dashboard

The repo now includes a small local dashboard for button-driven use:

```bash
pip install streamlit
streamlit run dashboard/app.py
```

It wraps the existing scripts as subprocesses, shows the latest stdout, and exposes the basic scrape controls from the current pipeline.

## Typical run

Extract cards:

```bash
python3 scripts/extract_checklist.py \
  --input "/path/to/checklist.xlsx" \
  --output data/processed/cards.csv
```

Sync into the master catalog:

```bash
python3 scripts/sync_catalog.py \
  --cards data/processed/cards.csv \
  --db data/app.db \
  --catalog data/processed/catalog.csv \
  --category sports \
  --sport-or-game nba \
  --year 2025 \
  --brand Topps \
  --set-text "topps chrome"
```

Generate query manifest into SQLite:

```bash
python3 scripts/generate_queries.py \
  --db data/app.db
```

Optional query CSV export:

```bash
python3 scripts/generate_queries.py \
  --db data/app.db \
  --output data/processed/queries.csv
```

Scrape broad raw listing rows:

```bash
python3 scripts/scrape_ebay_sold.py \
  --db data/app.db \
  --append-existing \
  --since-last-sold-date \
  --max-pages 10 \
  --delay-seconds 1.0 \
  --listing-mode both
```

Process raw rows into cleaner comps:

```bash
python3 scripts/process_raw_listings.py \
  --db data/app.db \
  --output data/processed/ebay_cleaned_comps.csv \
  --rejects-output data/processed/ebay_rejected_rows.csv
```

Refresh scrape state from SQLite raw rows:

```bash
python3 scripts/build_scrape_state.py \
  --db data/app.db \
  --state data/processed/scrape_state.csv
```

## Files

- `data/app.db`: SQLite source of truth for catalog, queries, scrape_state, raw_listings, processed_listings, rejected_listings, and scrape_runs
- `data/processed/cards.csv`: checklist-derived cards
- `data/processed/catalog.csv`: master tracked-item catalog across sets/categories
- `data/processed/queries.csv`: pre-generated search manifest
- `data/processed/scrape_state.csv`: per-item scrape progress snapshot
- `data/raw/ebay_raw_listings.csv`: broad raw scraped listings with query provenance
- `data/processed/ebay_cleaned_comps.csv`: filtered and deduped comps
- `data/processed/ebay_rejected_rows.csv`: optional rejects for audit/debugging
- `data/processed/scrape_run_log.csv`: run-level telemetry and quality flags

## Notes

- The raw scrape stage now stores candidate listings with minimal judgment. Filtering happens later.
- You do not need Postgres yet. `data/app.db` is the current lightweight scaling layer for the routine pipeline.
- Query variants are generated up front, so changing filter logic does not require regenerating searches.
- New checklist spreadsheets can be extracted into `cards.csv`, synced into `data/app.db`, and then included in future query generations.
- A full run across all 1,254 cards with 3 query variants produces 3,762 queries, so `--max-pages 10` is a large network job. Use small slices first.
- `--max-pages 0` means no page cap, similar to `--limit-queries 0`.
- `scrape_ebay_sold.py` supports `--since-date` and per-card `--since-last-sold-date` for incremental collection.
- `process_raw_listings.py` carries the title filtering, player/card-number matching, parallel detection, and final dedupe logic.
