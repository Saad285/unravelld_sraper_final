"""
StyleScout Output Pipeline
============================
Data export pipeline that handles deduplication, serialization, and file output.

Exports:
  - JSON  : Full dump for Module 11 (ML/NLP cleansing pipeline)
  - JSONL : Streaming format for large datasets / incremental ingestion
  - Telemetry : Run reports for Module 12 (Admin Panel)
  - Brand Summary : Aggregated product counts per brand and demographic
"""

import json
import logging
from pathlib import Path
from datetime import datetime, timezone
from collections import defaultdict

from stylescout_scraper.core.schema import ScrapedProduct
from stylescout_scraper.core.telemetry import ScrapeRunReport


class OutputPipeline:
    """Data export pipeline with deduplication.

    Exports:
      - JSON: Full dump for Module 11 (ML/NLP cleansing pipeline)
      - JSONL: Streaming format for large datasets
      - Telemetry: Run reports for Module 12 (Admin Panel)
    """

    def __init__(self, output_dir: Path = Path("output")):
        self.output_dir = output_dir
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.logger = logging.getLogger("stylescout.pipeline")

    # ------------------------------------------------------------------
    # JSON export (Module 11 handoff)
    # ------------------------------------------------------------------

    def export_json(
        self,
        products: list[ScrapedProduct],
        filename: str = "scraped_products.json",
    ) -> Path:
        """Export deduplicated products as a single JSON array.

        This is the primary handoff format for Module 11 (ML/NLP cleansing).
        Includes metadata envelope with export timestamp and product count.

        Args:
            products: Raw list of scraped products (may contain duplicates).
            filename: Output filename within ``self.output_dir``.

        Returns:
            Absolute path to the written JSON file.
        """
        unique_products = self.deduplicate(products)
        output_path = self.output_dir / filename

        # Build envelope with metadata for downstream consumers
        payload = {
            "export_timestamp": datetime.now(timezone.utc).isoformat(),
            "total_products": len(unique_products),
            "deduplicated_from": len(products),
            "products": [p.to_dict() for p in unique_products],
        }

        output_path.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False, default=str),
            encoding="utf-8",
        )
        self.logger.info(
            "Exported %d products to JSON → %s (deduped from %d)",
            len(unique_products), output_path, len(products),
        )
        return output_path

    # ------------------------------------------------------------------
    # JSONL export (streaming / large datasets)
    # ------------------------------------------------------------------

    def export_jsonl(
        self,
        products: list[ScrapedProduct],
        filename: str = "scraped_products.jsonl",
    ) -> Path:
        """Export deduplicated products as newline-delimited JSON (JSONL).

        One JSON object per line – ideal for streaming ingestion, Spark/Dask
        pipelines, and incremental processing of large datasets.

        Args:
            products: Raw list of scraped products (may contain duplicates).
            filename: Output filename within ``self.output_dir``.

        Returns:
            Absolute path to the written JSONL file.
        """
        unique_products = self.deduplicate(products)
        output_path = self.output_dir / filename

        with output_path.open("w", encoding="utf-8") as fh:
            for product in unique_products:
                line = json.dumps(product.to_dict(), ensure_ascii=False, default=str)
                fh.write(line + "\n")

        self.logger.info(
            "Exported %d products to JSONL -> %s (deduped from %d)",
            len(unique_products), output_path, len(products),
        )
        return output_path

    # ------------------------------------------------------------------
    # Telemetry export (Module 12 Admin Panel)
    # ------------------------------------------------------------------

    def export_telemetry(
        self,
        reports: list[ScrapeRunReport],
        filename: str = "telemetry_report.json",
    ) -> Path:
        """Serialize run telemetry reports for Module 12 (Admin Panel).

        Includes per-brand reports and an aggregate summary with success rate,
        total duration, and product counts.

        Args:
            reports: List of telemetry reports from the orchestrator.
            filename: Output filename within ``self.output_dir``.

        Returns:
            Absolute path to the written telemetry JSON file.
        """
        output_path = self.output_dir / filename

        # Compute aggregate summary statistics
        report_dicts = [r.to_dict() for r in reports]
        total_brands = len(report_dicts)
        total_products = sum(r.get("products_scraped", 0) for r in report_dicts)
        successful = sum(1 for r in report_dicts if r.get("success", False))
        success_rate = (successful / total_brands * 100) if total_brands > 0 else 0.0
        total_duration = sum(r.get("duration_seconds", 0.0) for r in report_dicts)

        payload = {
            "export_timestamp": datetime.now(timezone.utc).isoformat(),
            "summary": {
                "total_brands": total_brands,
                "successful_brands": successful,
                "failed_brands": total_brands - successful,
                "success_rate_pct": round(success_rate, 2),
                "total_products": total_products,
                "total_duration_seconds": round(total_duration, 2),
            },
            "brand_reports": report_dicts,
        }

        output_path.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False, default=str),
            encoding="utf-8",
        )
        self.logger.info(
            "Exported telemetry for %d brands -> %s (success rate: %.1f%%)",
            total_brands, output_path, success_rate,
        )
        return output_path

    # ------------------------------------------------------------------
    # Deduplication
    # ------------------------------------------------------------------

    def deduplicate(self, products: list[ScrapedProduct]) -> list[ScrapedProduct]:
        """Deduplicate products by (raw_brand_id, raw_sku) pair.

        If ``raw_sku`` is empty/None, falls back to (raw_brand_id, product_url)
        as the deduplication key.  Keeps the *first* occurrence encountered.

        Args:
            products: Full list of scraped products, possibly with duplicates.

        Returns:
            List of unique products preserving original order.
        """
        seen: set[tuple[str, str]] = set()
        unique: list[ScrapedProduct] = []

        for product in products:
            pd = product.to_dict()
            brand_id = pd.get("raw_brand_id", "")

            # Primary key: (brand_id, sku); fallback: (brand_id, url)
            sku = pd.get("raw_sku", "") or ""
            if sku:
                dedup_key = (brand_id, sku)
            else:
                dedup_key = (brand_id, pd.get("product_url", ""))

            if dedup_key not in seen:
                seen.add(dedup_key)
                unique.append(product)

        duplicates_removed = len(products) - len(unique)
        if duplicates_removed > 0:
            self.logger.info(
                "Deduplication: %d duplicates removed (%d -> %d)",
                duplicates_removed, len(products), len(unique),
            )
        return unique

    # ------------------------------------------------------------------
    # Brand summary
    # ------------------------------------------------------------------

    def export_brand_summary(
        self,
        products: list[ScrapedProduct],
        filename: str = "brand_summary.json",
    ) -> Path:
        """Generate and export a per-brand product summary.

        Groups products by brand and counts total products and breakdown by
        demographic (e.g. men, women, unisex).

        Args:
            products: Deduplicated (or raw) product list.
            filename: Output filename within ``self.output_dir``.

        Returns:
            Absolute path to the written brand summary JSON file.
        """
        output_path = self.output_dir / filename

        # Accumulate counts per brand and demographic
        brand_stats: dict[str, dict] = defaultdict(
            lambda: {"total_products": 0, "demographics": defaultdict(int)}
        )

        for product in products:
            pd = product.to_dict()
            brand = pd.get("raw_brand_id", "unknown")
            demographic = pd.get("demographic", "unknown")

            brand_stats[brand]["total_products"] += 1
            brand_stats[brand]["demographics"][demographic] += 1

        # Convert defaultdicts to regular dicts for serialization
        summary = {
            "export_timestamp": datetime.now(timezone.utc).isoformat(),
            "total_brands": len(brand_stats),
            "total_products": len(products),
            "brands": {
                brand: {
                    "total_products": stats["total_products"],
                    "demographics": dict(stats["demographics"]),
                }
                for brand, stats in sorted(brand_stats.items())
            },
        }

        output_path.write_text(
            json.dumps(summary, indent=2, ensure_ascii=False, default=str),
            encoding="utf-8",
        )
        self.logger.info(
            "Exported brand summary for %d brands -> %s",
            len(brand_stats), output_path,
        )
        return output_path
