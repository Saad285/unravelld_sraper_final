"""
StyleScout Scraper Orchestrator
================================
Async orchestrator that loads brand configs, dispatches to the correct engine,
and collects all scraped products + telemetry reports.

Execution strategy by engine class:
  - Shopify  (Class A): Concurrent via asyncio.gather, semaphore-limited (default 5)
  - Static   (Class B): Concurrent via asyncio.gather, semaphore-limited (default 3)
  - Playwright (Class C): Sequential on a shared browser context (Playwright limitation)
"""

import asyncio
import logging
from pathlib import Path
from datetime import datetime, timezone
from collections import defaultdict

from stylescout_scraper.core.schema import ScrapedProduct
from stylescout_scraper.core.config_loader import BrandConfig, load_all_brands
from stylescout_scraper.core.telemetry import ScrapeRunReport, track_execution
from stylescout_scraper.core.exceptions import BrandScraperException
from stylescout_scraper.core.base_scraper import BaseBrandScraper
from stylescout_scraper.engines import ENGINE_MAP, ShopifyEngine, StaticEngine, PlaywrightEngine
from stylescout_scraper.pipelines.supabase_pipeline import upload_products_to_supabase


class ScraperOrchestrator:
    """Async orchestrator: loads configs, dispatches to engines, collects results.

    Execution strategy:
      - Shopify (Class A): Concurrent via asyncio.gather with semaphore (max 5)
      - Static (Class B): Concurrent via asyncio.gather with semaphore (max 3)
      - Playwright (Class C): Sequential on shared browser (Playwright limitation)
    """

    DEFAULT_CONFIGS_DIR = Path(__file__).parent / "configs" / "brands"

    def __init__(
        self,
        configs_dir: Path | None = None,
        max_shopify_concurrent: int = 1,
        max_static_concurrent: int = 3,
        output_dir: Path | None = None,
        supabase_enabled: bool = False,
    ):
        self.configs_dir = configs_dir or self.DEFAULT_CONFIGS_DIR
        self.max_shopify_concurrent = max_shopify_concurrent
        self.max_static_concurrent = max_static_concurrent
        self.output_dir = output_dir
        self.supabase_enabled = supabase_enabled
        self.logger = logging.getLogger("stylescout.orchestrator")

        # Accumulated results across all engine batches
        self.all_products: list[ScrapedProduct] = []
        self.all_reports: list[ScrapeRunReport] = []

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def run_all(
        self,
        brand_filter: list[str] | None = None,
        engine_filter: list[str] | None = None,
    ) -> tuple[list[ScrapedProduct], list[ScrapeRunReport]]:
        """Main entry point – load configs, dispatch engines, return results.

        Args:
            brand_filter: Optional list of brand_id strings to include.
            engine_filter: Optional list of engine_type strings to include.

        Returns:
            Tuple of (all scraped products, all telemetry reports).
        """
        run_start = datetime.now(timezone.utc)
        self.logger.info("Starting StyleScout scrape run at %s", run_start.isoformat())

        # 1. Load all enabled brand configs from the configs directory
        configs = load_all_brands(self.configs_dir)
        self.logger.info("Loaded %d enabled brand config(s) from %s", len(configs), self.configs_dir)

        # 2. Apply optional filters
        if brand_filter:
            brand_set = set(b.lower() for b in brand_filter)
            configs = [c for c in configs if c.brand_id.lower() in brand_set]
            self.logger.info("Brand filter applied – %d brand(s) remaining", len(configs))

        if engine_filter:
            engine_set = set(e.lower() for e in engine_filter)
            configs = [c for c in configs if c.engine_type.lower() in engine_set]
            self.logger.info("Engine filter applied – %d brand(s) remaining", len(configs))

        if not configs:
            self.logger.warning("No brands matched the given filters – nothing to scrape")
            return self.all_products, self.all_reports

        # 3. Group configs by engine_type
        engine_groups: dict[str, list[BrandConfig]] = defaultdict(list)
        for cfg in configs:
            engine_groups[cfg.engine_type.lower()].append(cfg)

        for engine_type, group in engine_groups.items():
            self.logger.info("  Engine %-12s : %d brand(s)", engine_type, len(group))

        # 4. Run Shopify brands (Class A – concurrent, semaphore-limited)
        if "shopify" in engine_groups:
            self.logger.info("-> Running Shopify batch (%d brands, max %d concurrent)",
                             len(engine_groups["shopify"]), self.max_shopify_concurrent)
            await self._run_shopify_batch(engine_groups["shopify"])

        # 5. Run Static brands (Class B – concurrent, semaphore-limited)
        if "static" in engine_groups:
            self.logger.info("-> Running Static batch (%d brands, max %d concurrent)",
                             len(engine_groups["static"]), self.max_static_concurrent)
            await self._run_static_batch(engine_groups["static"])

        # 6. Run Playwright brands (Class C – sequential, shared browser)
        if "playwright" in engine_groups:
            self.logger.info("Running Playwright batch (%d brands, sequential)",
                             len(engine_groups["playwright"]))
            await self._run_playwright_batch(engine_groups["playwright"])

        # 7. Final summary
        elapsed = (datetime.now(timezone.utc) - run_start).total_seconds()
        self.logger.info(
            "Scraping complete: %d products from %d brands in %.1fs",
            len(self.all_products), len(self.all_reports), elapsed,
        )

        return self.all_products, self.all_reports

    # ------------------------------------------------------------------
    # Engine-specific batch runners
    # ------------------------------------------------------------------

    async def _run_shopify_batch(self, configs: list[BrandConfig]) -> None:
        """Run all Shopify engine brands concurrently with a semaphore."""
        semaphore = asyncio.Semaphore(self.max_shopify_concurrent)
        scrapers = [ShopifyEngine(cfg) for cfg in configs]

        # Dispatch all at once; the semaphore limits true concurrency
        tasks = [
            asyncio.create_task(
                self._run_single_scraper(scraper, semaphore=semaphore),
                name=f"shopify-{scraper.config.brand_id}",
            )
            for scraper in scrapers
        ]
        await asyncio.gather(*tasks, return_exceptions=True)

    async def _run_static_batch(self, configs: list[BrandConfig]) -> None:
        """Run all Static engine brands concurrently with a semaphore."""
        semaphore = asyncio.Semaphore(self.max_static_concurrent)
        scrapers = [StaticEngine(cfg) for cfg in configs]

        tasks = [
            asyncio.create_task(
                self._run_single_scraper(scraper, semaphore=semaphore),
                name=f"static-{scraper.config.brand_id}",
            )
            for scraper in scrapers
        ]
        await asyncio.gather(*tasks, return_exceptions=True)

    async def _run_playwright_batch(self, configs: list[BrandConfig]) -> None:
        """Run Playwright engine brands sequentially on a shared browser context.

        Playwright's Chromium instance is expensive – we share one browser and
        create a single browser context with realistic fingerprinting.
        """
        # Lazy import so that playwright isn't required unless this engine is used
        from playwright.async_api import async_playwright
        from playwright_stealth import Stealth

        async with Stealth().use_async(async_playwright()) as pw:
            # Launch headless Chromium with anti-detection flags
            browser = await pw.chromium.launch(
                headless=True,
                args=[
                    "--no-sandbox",
                    "--disable-blink-features=AutomationControlled",
                ],
            )
            self.logger.debug("Playwright browser launched (headless Chromium)")

            # Shared browser context with realistic fingerprinting
            context = await browser.new_context(
                user_agent=(
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/120.0.0.0 Safari/537.36"
                ),
                viewport={"width": 1366, "height": 768},
                locale="en-US",
            )
            self.logger.debug("Browser context created with custom user-agent and viewport")

            try:
                # Sequential execution – Playwright doesn't support parallel page usage well
                for cfg in configs:
                    scraper = PlaywrightEngine(cfg)
                    scraper.set_browser_context(context)
                    await self._run_single_scraper(scraper, semaphore=None)
            finally:
                await context.close()
                await browser.close()
                self.logger.debug("Playwright browser closed")

    # ------------------------------------------------------------------
    # Single-scraper execution
    # ------------------------------------------------------------------

    async def _run_single_scraper(
        self,
        scraper: BaseBrandScraper,
        semaphore: asyncio.Semaphore | None = None,
    ) -> None:
        """Execute a single brand scraper, collecting products and telemetry.

        The scraper is wrapped with ``track_execution`` to capture timing and
        error metadata.  Exceptions are caught and logged – one failing brand
        must never crash the entire batch.
        """
        brand_id = scraper.config.brand_id
        engine_type = scraper.config.engine_type

        # Define the tracked scrape function inline
        @track_execution(brand_id=brand_id, engine_type=engine_type)
        async def _tracked_scrape() -> list[ScrapedProduct]:
            return await scraper.scrape()

        async def _do_scrape() -> None:
            self.logger.info("  |- Scraping %-20s [engine=%s]", brand_id, engine_type)
            try:
                products, report = await _tracked_scrape()
                self.all_products.extend(products)
                self.all_reports.append(report)

                # 1. Stream to disk immediately to prevent RAM loss
                if self.output_dir and products:
                    import json
                    import dataclasses
                    self.output_dir.mkdir(parents=True, exist_ok=True)
                    jsonl_path = self.output_dir / "scraped_products.jsonl"
                    with open(jsonl_path, "a", encoding="utf-8") as f:
                        for p in products:
                            try:
                                f.write(json.dumps(p.to_dict()) + "\n")
                            except AttributeError:
                                f.write(json.dumps(dataclasses.asdict(p)) + "\n")

                # 2. Stream directly to Supabase (per-brand, no file needed)
                if self.supabase_enabled and products:
                    self.logger.info(
                        "  |- Uploading %d products from %s to Supabase...",
                        len(products), brand_id,
                    )
                    try:
                        stats = upload_products_to_supabase(products, batch_size=100)
                        self.logger.info(
                            "  |- Supabase [%s]: %d upserted | %d skipped | %d errors",
                            brand_id, stats["uploaded"], stats["skipped"], stats["errors"],
                        )
                    except Exception as sup_exc:
                        self.logger.error(
                            "  |- Supabase upload FAILED for %s: %s", brand_id, sup_exc
                        )

                self.logger.info(
                    "  |- %-20s OK - %d product(s) in %.2fs",
                    brand_id, len(products), report.to_dict().get("duration_seconds", 0),
                )
            except BrandScraperException as exc:
                self.logger.error("  |- %-20s FAILED (BrandScraperException): %s", brand_id, exc)
            except Exception as exc:  # noqa: BLE001 - intentional broad catch
                self.logger.exception("  |- %-20s UNEXPECTED ERROR: %s", brand_id, exc)

        # Acquire semaphore if provided (concurrent batches), else run directly
        if semaphore is not None:
            async with semaphore:
                await _do_scrape()
        else:
            await _do_scrape()

    # ------------------------------------------------------------------
    # Reporting
    # ------------------------------------------------------------------

    def print_summary(self) -> None:
        """Print a formatted summary table of the scrape run to stdout."""
        header = f"{'Brand':<25} {'Engine':<12} {'Products':>10} {'Duration':>10} {'Status':<10}"
        separator = "-" * len(header)

        print(f"\n{separator}")
        print("  STYLESCOUT SCRAPE SUMMARY")
        print(separator)
        print(header)
        print(separator)

        total_products = 0
        total_duration = 0.0

        for report in self.all_reports:
            rd = report.to_dict()
            brand = rd.get("brand_id", "unknown")
            engine = rd.get("engine_type", "unknown")
            count = rd.get("total_records", 0)
            duration = rd.get("duration_seconds", 0.0)
            status = "OK" if rd.get("success", False) else "FAIL"

            print(f"{brand:<25} {engine:<12} {count:>10} {duration:>9.2f}s {status:<10}")
            total_products += count
            total_duration += duration

        print(separator)
        print(f"{'TOTAL':<25} {'':12} {total_products:>10} {total_duration:>9.2f}s")
        print(f"{separator}\n")

