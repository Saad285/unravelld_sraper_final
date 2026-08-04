"""
StyleScout Scraper – CLI Entry Point
======================================
Usage:
    python -m stylescout_scraper [OPTIONS]

Examples:
    # Scrape all brands, export both JSON and JSONL
    python -m stylescout_scraper

    # Scrape only Shopify brands with verbose logging
    python -m stylescout_scraper --engines shopify -v

    # Dry-run – show what would be scraped without actually running
    python -m stylescout_scraper --dry-run

    # Scrape specific brands and output JSONL only
    python -m stylescout_scraper --brands zara hm uniqlo --format jsonl

Scheduling:
    # Cron (Linux/Mac) – run every 6 hours:
    #   0 */6 * * * cd /path/to/project && python -m stylescout_scraper --format jsonl >> /var/log/stylescout.log 2>&1
    #
    # Windows Task Scheduler:
    #   Action: python -m stylescout_scraper --format jsonl
    #   Working Directory: D:\\web_scraping
    #   Trigger: Daily / Every 6 hours
"""

import asyncio
import argparse
import logging
import sys
from pathlib import Path

from stylescout_scraper.core.config_loader import load_all_brands
from stylescout_scraper.orchestrator import ScraperOrchestrator
from stylescout_scraper.pipelines import OutputPipeline

logger = logging.getLogger("stylescout.cli")


# ------------------------------------------------------------------
# Logging setup
# ------------------------------------------------------------------

def setup_logging(verbose: bool = False) -> None:
    """Configure root logging with a clean, aligned console format.

    Args:
        verbose: If True, set log level to DEBUG; otherwise INFO.
    """
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s | %(name)-30s | %(levelname)-7s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        handlers=[logging.StreamHandler(sys.stdout)],
    )


# ------------------------------------------------------------------
# Dry-run display
# ------------------------------------------------------------------

def _print_dry_run(configs_dir: Path, brand_filter: list[str] | None,
                   engine_filter: list[str] | None) -> None:
    """Load configs and display a formatted table of brands that would be scraped."""
    configs = load_all_brands(configs_dir)

    # Apply filters (same logic as orchestrator)
    if brand_filter:
        brand_set = set(b.lower() for b in brand_filter)
        configs = [c for c in configs if c.brand_id.lower() in brand_set]
    if engine_filter:
        engine_set = set(e.lower() for e in engine_filter)
        configs = [c for c in configs if c.engine_type.lower() in engine_set]

    header = f"{'#':<4} {'Brand ID':<25} {'Brand Name':<30} {'Engine':<12} {'Base URL':<45} {'Enabled':<8}"
    separator = "-" * len(header)

    print(f"\n{separator}")
    print("  STYLESCOUT DRY RUN - Brands that would be scraped")
    print(separator)
    print(header)
    print(separator)

    for idx, cfg in enumerate(configs, start=1):
        print(
            f"{idx:<4} {cfg.brand_id:<25} {cfg.brand_name:<30} "
            f"{cfg.engine_type:<12} {cfg.base_url:<45} {'Yes' if cfg.enabled else 'No':<8}"
        )

    print(separator)
    print(f"  Total: {len(configs)} brand(s)")

    # Breakdown by engine type
    engine_counts: dict[str, int] = {}
    for cfg in configs:
        engine_counts[cfg.engine_type] = engine_counts.get(cfg.engine_type, 0) + 1
    for engine, count in sorted(engine_counts.items()):
        print(f"    {engine:<12}: {count} brand(s)")

    print(f"{separator}\n")


# ------------------------------------------------------------------
# Async scrape runner
# ------------------------------------------------------------------

async def _run_scrape(args: argparse.Namespace) -> None:
    """Create orchestrator, run scrape, export results via pipeline."""
    # Resolve configs directory
    configs_dir = args.configs_dir if args.configs_dir else None

    # Initialize orchestrator
    orchestrator = ScraperOrchestrator(
        configs_dir=configs_dir,
        output_dir=args.output_dir
    )

    # Execute the scrape run
    products, reports = await orchestrator.run_all(
        brand_filter=args.brands,
        engine_filter=args.engines,
    )

    # Print the orchestrator summary table
    try:
        orchestrator.print_summary()
    except Exception as e:
        logger.warning(f"Could not print summary due to encoding error: {e}")

    if not products:
        logger.warning("No products scraped - skipping export")
        return

    # Initialize output pipeline
    pipeline = OutputPipeline(output_dir=args.output_dir)

    # Export in the requested format(s)
    if args.format in ("json", "both"):
        json_path = pipeline.export_json(products)
        logger.info("JSON export -> %s", json_path)

    if args.format in ("jsonl", "both"):
        jsonl_path = pipeline.export_jsonl(products)
        logger.info("JSONL export -> %s", jsonl_path)

    # Always export telemetry (for Module 12 Admin Panel)
    telemetry_path = pipeline.export_telemetry(reports)
    logger.info("Telemetry export -> %s", telemetry_path)

    # Always export brand summary
    brand_summary_path = pipeline.export_brand_summary(products)
    logger.info("Brand summary -> %s", brand_summary_path)

    # Grand total
    print(f"\n{'=' * 60}")
    print(f"  GRAND TOTAL: {len(products)} products from {len(reports)} brands")
    print(f"  Output directory: {args.output_dir.resolve()}")
    print(f"{'=' * 60}\n")


# ------------------------------------------------------------------
# Main CLI
# ------------------------------------------------------------------

def main() -> None:
    """Parse arguments and run the StyleScout scraper."""
    parser = argparse.ArgumentParser(
        prog="stylescout_scraper",
        description="StyleScout Multi-Engine Brand Scraper",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  python -m stylescout_scraper                        # Scrape all brands\n"
            "  python -m stylescout_scraper --engines shopify -v   # Shopify only, verbose\n"
            "  python -m stylescout_scraper --dry-run              # Preview brands\n"
            "  python -m stylescout_scraper --brands zara hm       # Specific brands\n"
        ),
    )
    parser.add_argument(
        "--brands", nargs="*", default=None,
        help="Filter specific brand IDs (space-separated)",
    )
    parser.add_argument(
        "--engines", nargs="*", default=None,
        choices=["shopify", "static", "playwright"],
        help="Filter by engine type",
    )
    parser.add_argument(
        "--configs-dir", type=Path, default=None,
        help="Custom brand configs directory",
    )
    parser.add_argument(
        "--output-dir", type=Path, default=Path("output"),
        help="Output directory (default: ./output)",
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Load configs and show what would be scraped without actually scraping",
    )
    parser.add_argument(
        "--format", choices=["json", "jsonl", "both"], default="both",
        help="Output format (default: both)",
    )
    parser.add_argument(
        "-v", "--verbose", action="store_true",
        help="Enable debug logging",
    )
    # To schedule via cron (Linux/Mac):
    #   0 */6 * * * cd /path/to/project && python -m stylescout_scraper --format jsonl >> /var/log/stylescout.log 2>&1
    # To schedule via Windows Task Scheduler:
    #   Action: python -m stylescout_scraper --format jsonl
    #   Working Directory: D:\web_scraping
    #   Trigger: Daily / Every 6 hours

    args = parser.parse_args()
    setup_logging(args.verbose)

    logger.info("StyleScout Scraper starting up…")

    # Dry-run mode: display config summary and exit
    if args.dry_run:
        configs_dir = args.configs_dir or ScraperOrchestrator.DEFAULT_CONFIGS_DIR
        _print_dry_run(configs_dir, args.brands, args.engines)
        sys.exit(0)

    # Normal mode: run the full scraping pipeline
    try:
        asyncio.run(_run_scrape(args))
    except KeyboardInterrupt:
        # Graceful shutdown on Ctrl+C
        print("\n\n⚠  Scraping interrupted by user (Ctrl+C)")
        logger.warning("Scraping interrupted by user")
        sys.exit(130)  # Standard exit code for SIGINT
    except Exception as exc:
        logger.exception("Fatal error during scrape run: %s", exc)
        sys.exit(1)


if __name__ == "__main__":
    main()
