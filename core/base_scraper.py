"""Abstract base scraper that all three engine classes extend."""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from typing import Any

from .config_loader import BrandConfig
from .schema import ScrapedProduct, ProductAttributes, safe_float
from .normalizer import ProductNormalizer


class BaseBrandScraper(ABC):
    """Abstract base class for every brand scraper engine.

    Subclasses must implement :pymethod:`engine_type` (property) and
    :pymethod:`scrape` (async entry point).  The concrete helpers
    :pymethod:`_normalize` and :pymethod:`_build_product_url` are
    shared across all engines.

    Args:
        config: Fully-resolved :class:`BrandConfig` for the target brand.
    """

    def __init__(self, config: BrandConfig) -> None:
        self.config: BrandConfig = config
        self.logger: logging.Logger = logging.getLogger(
            f"stylescout.scraper.{config.brand_id}"
        )

    # ------------------------------------------------------------------
    # Abstract interface
    # ------------------------------------------------------------------

    @property
    @abstractmethod
    def engine_type(self) -> str:
        """Return the engine class label: ``'shopify'``, ``'static'``, or ``'playwright'``."""

    @abstractmethod
    async def scrape(self) -> list[ScrapedProduct]:
        """Execute the scrape pipeline and return normalized product records.

        Returns:
            A list of :class:`ScrapedProduct` instances.
        """

    # ------------------------------------------------------------------
    # Concrete helpers
    # ------------------------------------------------------------------

    def _normalize(
        self,
        raw_brand_id: str,
        raw_title: str,
        raw_current_price: Any,
        raw_original_price: Any,
        raw_sku: str,
        product_url: str,
        image_urls: list[str | None],
        sizes: list[str | None],
        available_sizes: list[str | None],
        colors: list[str | None],
        category_tags: list[str | None],
        gender: str,
        description: str = "",
        size_chart_html: str = "",
        in_stock: bool = True,
    ) -> ScrapedProduct:
        """Build a :class:`ScrapedProduct` from raw, heterogeneous input.

        This helper applies :func:`safe_float` to prices, strips
        whitespace from strings, and filters ``None`` values out of
        lists so that downstream consumers receive clean data.

        Args:
            raw_brand_id: Brand slug.
            raw_title: Product title (will be stripped).
            raw_current_price: Selling price — any format accepted by
                :func:`safe_float`.
            raw_original_price: Original price — same flexibility.
            raw_sku: SKU string (will be stripped).
            product_url: Absolute or root-relative product URL.
            image_urls: Image URL strings (``None`` entries filtered).
            sizes: Size labels (``None`` entries filtered).
            colors: Colour labels (``None`` entries filtered).
            category_tags: Category tags (``None`` entries filtered).
            gender: Free-text demographic label.
            description: Product description text.
            in_stock: True if available for purchase, else False.

        Returns:
            A fully-populated :class:`ScrapedProduct`.
        """
        raw_sizes = [s for s in sizes if s is not None]
        raw_available_sizes = [s for s in available_sizes if s is not None]
        raw_colors = [c for c in colors if c is not None]
        raw_tags = [t for t in category_tags if t is not None]
        
        normalized = ProductNormalizer.process(
            brand_id=raw_brand_id or "",
            title=raw_title or "",
            description=description or "",
            raw_colors=raw_colors,
            raw_sizes=raw_sizes,
            raw_demographic=gender or "",
            raw_tags=raw_tags
        )

        return ScrapedProduct(
            raw_brand_id=raw_brand_id.strip() if raw_brand_id else "",
            raw_title=raw_title.strip() if raw_title else "",
            raw_current_price=safe_float(raw_current_price),
            raw_original_price=safe_float(raw_original_price),
            raw_sku=raw_sku.strip() if raw_sku else "",
            product_url=product_url.strip() if product_url else "",
            image_urls=[u for u in image_urls if u is not None],
            description=description.strip() if description else "",
            size_chart_html=size_chart_html.strip() if size_chart_html else "",
            in_stock=in_stock,
            raw_attributes=ProductAttributes(
                sizes=raw_sizes,
                available_sizes=raw_available_sizes,
                colors=raw_colors,
                category_tags=raw_tags,
                gender=gender.strip() if gender else "",
            ),
            normalized=normalized
        )

    def _build_product_url(self, path: str) -> str:
        """Resolve *path* into a fully-qualified URL.

        If *path* already starts with ``http`` it is returned unchanged.
        If it begins with ``/`` the brand's ``base_url`` is prepended.
        Otherwise it is returned as-is (best-effort).

        Args:
            path: Absolute URL or root-relative path.

        Returns:
            A fully-qualified URL string.
        """
        if not path:
            return ""
        if path.startswith("http"):
            return path
        base = self.config.base_url.rstrip("/")
        if path.startswith("/"):
            return f"{base}{path}"
        return path
