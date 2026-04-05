# Chrome Analysis

This workspace is now organized around a three-stage scrape pipeline:

1. Extract cards from the checklist workbook
2. Pre-generate reusable search queries
3. Scrape broad raw listing rows, then process them offline

It also now has a lightweight catalog/state layer so you can keep adding new checklist spreadsheets without needing Postgres yet.

## Scripts

- `scripts/extract_checklist.py`: create `cards.csv` from the Topps checklist workbook
- `scripts/generate_queries.py`: create `queries.csv` from `cards.csv`
- `scripts/sync_catalog.py`: merge checklist-derived cards into a master `catalog.csv`
- `scripts/build_scrape_state.py`: derive `scrape_state.csv` from raw scrape output
- `scripts/scrape_ebay_sold.py`: scrape raw sold-listing rows from `queries.csv`
- `scripts/process_raw_listings.py`: filter, classify, and dedupe raw rows into cleaner comps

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

Generate query manifest:

```bash
python3 scripts/generate_queries.py \
  --cards data/processed/cards.csv \
  --output data/processed/queries.csv
```

Or, if you want the scalable path for multiple sets, sync into the master catalog and generate queries from that:

```bash
python3 scripts/sync_catalog.py \
  --cards data/processed/cards.csv \
  --catalog data/processed/catalog.csv \
  --category sports \
  --sport-or-game nba \
  --year 2025 \
  --brand Topps \
  --set-text "topps chrome"
```

```bash
python3 scripts/generate_queries.py \
  --catalog data/processed/catalog.csv \
  --output data/processed/queries.csv
```

Scrape broad raw listing rows:

```bash
python3 scripts/scrape_ebay_sold.py \
  --queries data/processed/queries.csv \
  --output data/raw/ebay_raw_listings.csv \
  --append-existing \
  --max-pages 10 \
  --delay-seconds 1.0 \
  --listing-mode both
```

Process raw rows into cleaner comps:

```bash
python3 scripts/process_raw_listings.py \
  --input data/raw/ebay_raw_listings.csv \
  --output data/processed/ebay_cleaned_comps.csv \
  --rejects-output data/processed/ebay_rejected_rows.csv
```

Build scrape state from accumulated raw output:

```bash
python3 scripts/build_scrape_state.py \
  --raw data/raw/ebay_raw_listings.csv \
  --catalog data/processed/catalog.csv \
  --state data/processed/scrape_state.csv
```

## Files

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
- You do not need Postgres yet. `catalog.csv` and `scrape_state.csv` are the current lightweight scaling layer.
- Query variants are generated up front, so changing filter logic does not require regenerating searches.
- New checklist spreadsheets can be extracted into `cards.csv`, synced into `catalog.csv`, and then included in future query generations.
- A full run across all 1,254 cards with 3 query variants produces 3,762 queries, so `--max-pages 10` is a large network job. Use small slices first.
- `--max-pages 0` means no page cap, similar to `--limit-queries 0`.
- `scrape_ebay_sold.py` supports `--since-date` and `--since-last-sold-date` for incremental collection.
- `process_raw_listings.py` carries the title filtering, player/card-number matching, parallel detection, and final dedupe logic.
