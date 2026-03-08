# Chrome Analysis

This folder is now trimmed to the pieces needed for a simple eBay sold-listing scrape.

## What remains

- `scripts/extract_checklist.py`: extract cards from a Topps checklist workbook into CSV
- `scripts/scrape_ebay_sold.py`: scrape sold/completed eBay search results
- `scripts/fetch_ebay_sold.py`: optional eBay Browse API version if you already have a token
- `data/processed/cards.csv`: extracted checklist cards
- `data/raw/ebay_comps.csv`: scraped sold listings
- `data/raw/comps_template.csv`: CSV schema reference

## Typical run

Extract cards from the checklist workbook:

```bash
python3 scripts/extract_checklist.py \
  --input "/path/to/checklist.xlsx" \
  --output data/processed/cards.csv
```

Scrape sold listings:

```bash
python3 scripts/scrape_ebay_sold.py \
  --cards data/processed/cards.csv \
  --output data/raw/ebay_comps.csv \
  --limit-cards 250 \
  --max-pages 2 \
  --delay-seconds 1.0 \
  --listing-mode both
```

Append only new listings to an existing scrape:

```bash
python3 scripts/scrape_ebay_sold.py \
  --cards data/processed/cards.csv \
  --output data/raw/ebay_comps.csv \
  --append-existing \
  --limit-cards 250 \
  --max-pages 2 \
  --delay-seconds 1.0 \
  --listing-mode both
```

## Notes

- `data/processed/scrape_run_log.csv` records scrape-level metrics and quality flags.
- Start with a small `--limit-cards` and `--max-pages` while tuning filters.
- Use `--exclude-graded` and `--exclude-lots` if you want tighter raw comps.
- If you hit TLS issues, `scrape_ebay_sold.py` supports `--ca-bundle` and `--insecure-skip-tls-verify`.
