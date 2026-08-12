# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

StyleScout Scraper — an async Python scraping framework that pulls product catalogs from 57+ Pakistani
clothing brand websites, normalizes them into a common schema, and streams them into Supabase. It is one
module (the scraping module) of a larger FYP (final year project) system; the `models/` subpackage contains
separate, standalone ML training scripts for downstream classification tasks (gender, fashion-filter,
color-normalization, garment classification, fake-discount detection) that are largely **not** wired into
the live scrape run — check with `grep -r "models\."` before assuming a model module is invoked from the
scraper path.

This directory (`stylescout_scraper/`) is itself imported as a package named `stylescout_scraper` — all
internal imports use the fully-qualified form (e.g. `from stylescout_scraper.core.schema import ...`), so
the project's parent directory must be on `PYTHONPATH` / be the CWD when running `python -m stylescout_scraper`.

## Commands

Run the scraper (all commands are run from the parent directory of `stylescout_scraper/`):

```bash
# Scrape everything, upload to Supabase (default), no local files
python -m stylescout_scraper

# Preview what would run without scraping
python -m stylescout_scraper --dry-run

# Filter by brand or engine
python -m stylescout_scraper --brands sapphire khaadi
python -m stylescout_scraper --engines shopify -v
d:\FYP\StyleScout_latest\unravelld_sraper_final\run_scraper.py
python main.py --engines shopify -v

# Local files only, skip Supabase
python -m stylescout_scraper --no-db --format both

# Skip the review-scraping pass for a faster catalog-only run (Shopify only)
python -m stylescout_scraper --engines shopify --no-reviews

# Test Supabase connectivity/credentials only
python -m stylescout_scraper --test-db
```

Requires a `.env` file (loaded via `python-dotenv`) at the project root with `SUPABASE_URL` and
`SUPABASE_KEY` for any run that isn't `--no-db` or `--dry-run`.

There is no configured test suite, linter, or formatter in this repo (no `pytest.ini`/`pyproject.toml`
present) — do not assume `pytest`/`ruff`/`black` conventions unless you add the tooling yourself.

Regenerate all brand config JSON files from the source-of-truth Python dict:
```bash
python -m stylescout_scraper.configs.generate_configs
```
(Only use this if you're intentionally overwriting brand configs — see below.)

## Architecture

### Config-driven, three-engine dispatch

Every brand is one JSON file in `configs/brands/*.json`, loaded into a `BrandConfig` dataclass by
`core/config_loader.py`. Files starting with `_` (like `_template.json`) are skipped; invalid configs are
skipped with a warning, not a crash. `BrandConfig.engine_type` (`shopify` | `static` | `playwright`) decides
which engine class handles that brand — there is no per-brand code, only per-brand config.

`orchestrator.py` (`ScraperOrchestrator.run_all`) loads all enabled configs, groups them by engine type, and
runs each group with a different concurrency strategy:
- **Shopify** (`engines/shopify_engine.py`, ~50 of 57 brands) — hits the public `/products.json` endpoint
  directly (zero DOM parsing). Concurrent via `asyncio.gather` + semaphore (`max_shopify_concurrent`,
  default 1 — deliberately serialized to avoid tripping anti-bot defenses across many storefronts at once).
- **Static** (`engines/static_engine.py`) — `aiohttp` + `parsel` CSS/XPath parsing of server-rendered HTML,
  for Magento/SFCC-lite storefronts (Khaadi, Bareeze). Concurrent, semaphore-limited (`max_static_concurrent`,
  default 3). Selectors are 100% config-driven (`selectors` block in the brand JSON) — the engine has zero
  brand-specific logic.
- **Playwright** (`engines/playwright_engine.py`) — full browser automation for JS-heavy / anti-bot sites
  (Sapphire, Hopscotch). Runs **sequentially** on one shared `BrowserContext` that the orchestrator creates
  once and passes in via `set_browser_context()` — Playwright doesn't parallelize well within one context.
  Uses a three-tier extraction fallback per category, tried in order until one yields products: (1) XHR
  response interception for SFCC `Search-Show`/`ProductSearch` JSON APIs, (2) `__NEXT_DATA__` script tag
  extraction for Next.js sites, (3) DOM parsing with `parsel` selectors as a last resort.

All three engines subclass `core/base_scraper.py::BaseBrandScraper` and share `_normalize()` (builds a
`ScrapedProduct` from raw heterogeneous fields, applying `safe_float` price parsing and running the
normalizer) and `_build_product_url()` (resolves relative paths against `base_url`).

One failing brand must never abort the batch: `orchestrator._run_single_scraper` wraps every scrape in
`track_execution` (see `core/telemetry.py`) which catches exceptions and always returns a
`(products, ScrapeRunReport)` tuple, and the orchestrator itself catches `BrandScraperException`/`Exception`
per-brand around that.

### Shopify color/variant pipeline (the trickiest part of that engine)

`ShopifyEngine._parse_product` runs a documented 6-case pipeline to resolve product colors and map images to
colors, because Shopify's `/products.json` gives inconsistent signals across storefronts:
1. Single color option → all images belong to it, no `variant_ids` matching needed.
2. Multiple colors with `variant_ids` on images → map correctly via `_map_images_to_colors`.
3. Multiple colors but images carry no `variant_ids` → dump images to `_untagged`, set
   `color_needs_review = True` so it can be triaged downstream.
4. No color option at all → fall back to scanning title/body/handle text against `_KNOWN_COLOR_WORDS`
   (built from `core/normalizer.py`'s `COLOR_MAP`/`SHADE_HEX`) and XKCD color names (via `matplotlib.colors`).
5/6. Raw extracted color strings are passed through unmodified to `ProductNormalizer` — family/hex bucketing
   happens there, not in the engine.

`color_extraction_method` and `color_needs_review` are persisted on `ScrapedProduct` so downstream consumers
know how much to trust a given product's color data.

### Reviews are a fully separate pass

Review scraping (`ShopifyEngine._fetch_reviews_for_products`, using `core/review_extractor.py`) is an
isolated, best-effort second pass that does one extra GET per product PDP *after* the catalog pass completes
— it never touches color/variant parsing. It tries schema.org JSON-LD, then microdata, then named-selector
fallbacks for five specific review app providers (Judge.me, Shopify's native app, Loox, Stamped.io, Yotpo).
Toggle with `--no-reviews` (sets `SCRAPE_REVIEWS=false`) or per-brand `extra.scrape_reviews: false` in that
brand's config JSON. A missing/broken PDP just leaves `reviews: []` — it never raises.

### Normalization: raw fields vs. normalized fields

`core/schema.py::ScrapedProduct` carries two parallel views of the same data:
- `raw_attributes` (`ProductAttributes`) — exactly what the engine scraped (sizes, colors, tags, gender
  as free text), used for traceability/debugging.
- `normalized` (`NormalizedAttributes`) — output of `core/normalizer.py::ProductNormalizer.process()`, which
  does keyword/regex-based clustering (not ML) into color families + hex codes (with CIEDE2000 LAB distance
  fallback via the `colour`/`webcolors`/`matplotlib` libs for unrecognized color names), canonical sizes,
  demographics, fabric types, piece count, apparel type, occasions, and pattern type. This is the layer that
  downstream ML modules and the Supabase row-mapper (`pipelines/supabase_pipeline.py::_product_to_row`)
  consume — prefer reading from `normalized` over `raw_attributes` unless you specifically need the
  as-scraped value. `BRAND_VOCABULARY_MAP` in this file translates brand-specific jargon (e.g. Alkaram's
  "RTW" → "ready to wear") into the shared vocabulary before pattern matching runs.

### Output paths

Two independent sinks, both driven from `orchestrator._run_single_scraper` per-brand (not batched at the
end), so a mid-run crash doesn't lose already-scraped brands:
1. **Local JSONL** (`output/scraped_products.jsonl`, append mode) — written whenever `--output-dir` is set,
   regardless of `--format`.
2. **Supabase** (`pipelines/supabase_pipeline.py::upload_products_to_supabase`) — upserts on `product_url`
   (the unique key), batched (default 100 rows/call), enabled by default (`--no-db` to disable). Visual/text
   embedding columns are left `NULL` here by design — a separate downstream ML pipeline fills those in later.

`pipelines/output_pipeline.py::OutputPipeline` is a separate, fuller export path (JSON/JSONL/telemetry/brand
summary, all with dedup) used for `--format json|jsonl|both` — note its dedup key is `(brand_id, sku)` or
`(brand_id, url)`, which differs from the streaming JSONL writer in the orchestrator (which doesn't dedup at
all — dedup happens at export time, not scrape time).

## Adding or editing a brand

Brand configs are hand-authored JSON in `configs/brands/`, not regenerated from `generate_configs.py` in the
normal course of work — that script only reflects the *original* seed set of brands and will silently
overwrite hand-tuned selectors/categories for every brand if run. Copy `configs/brands/_template.json`,
required fields are `brand_id`, `brand_name`, `engine_type`, `base_url`; everything else has sane defaults
in `BrandConfig`. For a Shopify brand, `categories` entries typically only need `url_suffix` (the collection
path like `/collections/women`) — `config_loader.load_brand_config` auto-resolves `url` from
`base_url + url_suffix` when `url` is left empty. `option_aliases`, `exclude_url_suffixes`, and
`demographic_priority` are Shopify-only tuning knobs (see `sapphire.json` for a fully-worked example).
