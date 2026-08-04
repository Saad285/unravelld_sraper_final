"""
Class A Engine — Shopify Ecosystem (API-Driven)
================================================
Workhorse engine handling ~50/57 brands. Targets the public Shopify
``/products.json`` endpoint with async pagination and zero DOM parsing.

Shopify exposes a JSON API at:
    {base_url}/products.json?limit=250&page=N
Or per-collection:
    {base_url}/collections/{handle}/products.json?limit=250&page=N

Every product object includes a ``variants`` array with price,
compare_at_price, SKU, and option values — giving us complete
size/colour/markdown data without touching the storefront HTML.
"""

from __future__ import annotations

import asyncio
import logging
import random
from typing import Any

from curl_cffi import requests
from bs4 import BeautifulSoup

from stylescout_scraper.core.schema import ScrapedProduct, ProductAttributes, safe_float
from stylescout_scraper.core.base_scraper import BaseBrandScraper
from stylescout_scraper.core.config_loader import BrandConfig, CategoryConfig
from stylescout_scraper.core.exceptions import (
    BrandScraperException,
    SelectorNotFoundException,
    PaginationExhaustedException,
    RateLimitException,
)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

_USER_AGENT: str = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/120.0.0.0 Safari/537.36"
)

_REQUEST_TIMEOUT_SECONDS: int = 60

# Demographic keywords used for auto-detection from product metadata
_DEMO_WOMEN: set[str] = {"women", "woman", "womens", "women's", "ladies", "female"}
_DEMO_MEN: set[str] = {"men", "man", "mens", "men's", "male", "gents"}
_DEMO_KIDS: set[str] = {"kids", "kid", "children", "child", "boy", "boys", "girl", "girls", "junior", "infant", "baby"}


class ShopifyEngine(BaseBrandScraper):
    """Class A Engine: Shopify Ecosystem (API-Driven)

    Targets sites exposing ``/products.json?limit=250&page=X``.
    Extracts full catalog via async pagination with zero DOM parsing.
    Handles ``compare_at_price`` for markdown tracking and all variant data.
    """

    # ------------------------------------------------------------------
    # Engine identity
    # ------------------------------------------------------------------

    @property
    def engine_type(self) -> str:  # noqa: D401
        return "shopify"

    # ------------------------------------------------------------------
    # Public entry-point
    # ------------------------------------------------------------------

    async def scrape(self) -> list[ScrapedProduct]:
        """Iterate through every configured category (or the global catalog)
        and return a flat, deduplicated product list.

        Strategy:
        * If the brand config contains categories with a non-empty
          ``url_suffix`` (e.g. ``/collections/men``), we scrape each
          collection separately so that demographic/tag metadata is
          accurate.
        * Otherwise we fall back to the root ``/products.json``
          endpoint, which returns the entire catalog.
        """
        all_products: list[ScrapedProduct] = []

        # Build a shared curl_cffi session with proper headers and Chrome TLS fingerprint
        headers: dict[str, str] = {
            "User-Agent": _USER_AGENT,
            "Accept": "application/json",
        }
        timeout = _REQUEST_TIMEOUT_SECONDS

        async with requests.AsyncSession(headers=headers, timeout=timeout, impersonate="chrome110") as session:
            import os
            
            # Dynamically build a list of valid suffixes from either url_suffix or parsing the full url
            valid_categories = []
            if not os.environ.get("FORCE_GLOBAL_SCRAPE"):
                for cat in (self.config.categories or []):
                    suffix = getattr(cat, "url_suffix", "")
                    if not suffix and getattr(cat, "url", ""):
                        # Extract suffix from full URL by removing the base URL
                        full_url = cat.url
                        base = self.config.base_url.rstrip('/')
                        if full_url.startswith(base):
                            suffix = full_url[len(base):]
                    
                    if suffix:
                        cat.url_suffix = suffix
                        valid_categories.append(cat)

            if valid_categories:
                # Scrape each collection separately
                for category in valid_categories:
                    base_endpoint = (
                        f"{self.config.base_url.rstrip('/')}"
                        f"{category.url_suffix}/products.json"
                    )
                    self.logger.info(
                        "Scraping collection: %s (%s)",
                        category.url_suffix,
                        ", ".join(category.tags) if category.tags else "no tags",
                    )
                    products = await self._fetch_all_pages(session, base_endpoint, category)
                    all_products.extend(products)
            else:
                # No collection segmentation — scrape the global catalog
                base_endpoint = f"{self.config.base_url.rstrip('/')}/products.json"
                self.logger.info("Scraping global catalog: %s", base_endpoint)

                # Do NOT use a fallback category for global endpoints to avoid mislabeling everything.
                # Products will only get demographics if their tags explicitly contain them.
                products = await self._fetch_all_pages(session, base_endpoint, None)
                all_products.extend(products)

        self.logger.info(
            "Finished %s — total products scraped: %d",
            self.config.brand_name,
            len(all_products),
        )
        return all_products

    # ------------------------------------------------------------------
    # Pagination
    # ------------------------------------------------------------------

    async def _fetch_all_pages(
        self,
        session: requests.AsyncSession,
        base_endpoint: str,
        category: CategoryConfig | None,
    ) -> list[ScrapedProduct]:
        """Paginate through ``base_endpoint`` until the API returns an empty
        products array or we hit ``max_pages``."""

        products: list[ScrapedProduct] = []
        page_size: int = self.config.pagination.page_size or 250
        max_pages: int = self.config.pagination.max_pages or 50

        for page_num in range(1, max_pages + 1):
            url = f"{base_endpoint}?limit={page_size}&page={page_num}"

            data: dict[str, Any] = {}
            retries = 0
            max_retries = 3
            success = False

            while retries <= max_retries and not success:
                try:
                    data = await self._fetch_page(session, url)
                    success = True
                except RateLimitException as exc:
                    if retries < max_retries:
                        wait_time = exc.retry_after
                        self.logger.warning("Rate limit hit for %s on page %d. Retrying in %.1fs...", self.config.brand_id, page_num, wait_time)
                        await asyncio.sleep(wait_time)
                        retries += 1
                    else:
                        self.logger.error("Max retries exceeded for rate limit on %s.", self.config.brand_id)
                        raise
                except PaginationExhaustedException:
                    self.logger.info("Pagination exhausted at page %d", page_num)
                    break
            
            if not data and not success:
                break

            raw_products: list[dict[str, Any]] = data.get("products", [])

            if not raw_products:
                # Empty page signals end of catalog
                self.logger.info("Empty page %d — stopping pagination", page_num)
                break

            page_items: list[ScrapedProduct] = []
            for product_data in raw_products:
                try:
                    parsed = self._parse_product(product_data, category)
                    page_items.append(parsed)
                except Exception as exc:  # noqa: BLE001
                    # Log and skip malformed products instead of aborting
                    self.logger.warning(
                        "Skipping product id=%s: %s",
                        product_data.get("id", "?"),
                        exc,
                    )

            products.extend(page_items)
            self.logger.info(
                "Page %d: +%d products (total: %d)",
                page_num,
                len(page_items),
                len(products),
            )

            # Respect rate limiting between pages with random human-like jitter
            if self.config.rate_limit_seconds and page_num < max_pages:
                jitter = random.uniform(1.5, 3.5)
                await asyncio.sleep(self.config.rate_limit_seconds + jitter)

        return products

    # ------------------------------------------------------------------
    # Single-page fetch
    # ------------------------------------------------------------------

    async def _fetch_page(self, session: requests.AsyncSession, url: str) -> dict[str, Any]:
        """Fetch a single JSON page.  Raises domain-specific exceptions on
        HTTP errors so the caller can decide how to proceed."""

        try:
            resp = await session.get(url)
            if resp.status_code == 429:
                retry_after = resp.headers.get("Retry-After", "60")
                raise RateLimitException(
                    brand_id=self.config.brand_id,
                    status_code=429,
                    retry_after=float(retry_after) if retry_after.isdigit() else 60.0
                )

            if resp.status_code == 404:
                # Some Shopify stores return 404 when page > last page
                raise PaginationExhaustedException(
                    f"404 on {url} — treating as end of catalog"
                )

            if resp.status_code != 200:
                body_preview = resp.text[:300]
                raise BrandScraperException(
                    f"HTTP {resp.status_code} on {url}: {body_preview}"
                )

            return resp.json()

        except Exception as exc:
            raise BrandScraperException(
                f"Network error fetching {url}: {exc}"
            ) from exc

    # ------------------------------------------------------------------
    # Product parsing
    # ------------------------------------------------------------------

    def _parse_product(
        self,
        product_data: dict[str, Any],
        category: CategoryConfig | None,
    ) -> ScrapedProduct:
        """Transform a single Shopify product JSON object into a
        :class:`ScrapedProduct` via ``self._normalize()``."""

        # --- Basic fields ---
        title: str = product_data.get("title", "")
        handle: str = product_data.get("handle", "")
        product_id: int | str = product_data.get("id", "")
        vendor: str = product_data.get("vendor", "")
        product_type: str = product_data.get("product_type", "")
        tags: list[str] = product_data.get("tags", [])
        # Tags may come as a comma-separated string in some Shopify versions
        if isinstance(tags, str):
            tags = [t.strip() for t in tags.split(",") if t.strip()]

        # --- Variants → price, compare_at_price, SKU ---
        variants: list[dict[str, Any]] = product_data.get("variants", [])
        first_variant: dict[str, Any] = variants[0] if variants else {}

        raw_price: str = str(first_variant.get("price", "0"))
        raw_compare: str = str(first_variant.get("compare_at_price", "") or "")
        raw_sku: str = str(first_variant.get("sku", "") or "")

        # compare_at_price is the original/strike-through price
        # Only treat it as the original if it differs from the current price
        current_price_val = safe_float(raw_price)
        compare_price_val = safe_float(raw_compare)

        if compare_price_val and compare_price_val != current_price_val:
            raw_original_price = raw_compare
        else:
            raw_original_price = ""

        # --- Images ---
        images_data: list[dict[str, Any]] = product_data.get("images", [])
        image_urls: list[str] = [
            img.get("src", "") for img in images_data if img.get("src")
        ]

        # --- Sizes & Colours ---
        sizes, available_sizes, colors = self._extract_sizes_and_colors(product_data)

        # --- Product URL ---
        product_url = self._build_product_url(f"/products/{handle}")

        # --- Description ---
        description: str = self._clean_body_html(product_data.get("body_html", ""))

        # --- In-Stock Status ---
        in_stock: bool = True
        if variants:
            in_stock = any(v.get("available", False) for v in variants)

        # --- Demographic ---
        demographic = self._determine_demographic(product_data, category)

        # --- Category tags ---
        category_tags: list[str] = []
        if category and category.tags:
            category_tags = list(category.tags)
        if product_type:
            category_tags.append(product_type)
        # Deduplicate while preserving order
        seen: set[str] = set()
        deduped_tags: list[str] = []
        for tag in category_tags:
            tag_lower = tag.lower()
            if tag_lower not in seen:
                seen.add(tag_lower)
                deduped_tags.append(tag)
        category_tags = deduped_tags

        return self._normalize(
            raw_brand_id=self.config.brand_id,
            raw_title=title,
            raw_current_price=raw_price,
            raw_original_price=raw_original_price,
            raw_sku=raw_sku,
            product_url=product_url,
            image_urls=image_urls,
            sizes=sizes,
            available_sizes=available_sizes,
            colors=colors,
            category_tags=category_tags,
            gender=demographic,
            description=description,
            in_stock=in_stock,
        )

    # ------------------------------------------------------------------
    # Size / Colour extraction
    # ------------------------------------------------------------------

    def _extract_sizes_and_colors(
        self,
        product_data: dict[str, Any],
    ) -> tuple[list[str], list[str], list[str]]:
        """Extract all sizes, available sizes, and colours from Shopify variants.

        Returns:
            (all_sizes, available_sizes, colors)
            - all_sizes      : every size option on the product
            - available_sizes: only sizes where at least one variant is in stock
            - colors         : all colour options
        """
        sizes: list[str] = []
        colors: list[str] = []

        options: list[dict[str, Any]] = product_data.get("options", [])
        size_option_position: int | None = None  # which option position is "size"

        if options:
            for opt in options:
                opt_name: str = (opt.get("name") or "").strip().lower()
                opt_values: list[str] = opt.get("values", [])
                clean_values = [
                    v for v in opt_values
                    if v and v.lower() != "default title"
                ]

                if opt_name in {"size", "sizes", "taille"}:
                    sizes = clean_values
                    size_option_position = opt.get("position")  # 1-indexed
                elif opt_name in {"color", "colour", "colors", "colours", "couleur"}:
                    colors = clean_values

        # Fallback: derive from variant option fields when options are missing
        if not sizes and not colors:
            variants: list[dict[str, Any]] = product_data.get("variants", [])
            seen_sizes: set[str] = set()
            seen_colors: set[str] = set()

            for variant in variants:
                opt1: str = str(variant.get("option1", "") or "").strip()
                opt2: str = str(variant.get("option2", "") or "").strip()

                if opt1 and opt1.lower() != "default title":
                    if opt1 not in seen_sizes:
                        seen_sizes.add(opt1)
                        sizes.append(opt1)
                if opt2 and opt2.lower() != "default title":
                    if opt2 not in seen_colors:
                        seen_colors.add(opt2)
                        colors.append(opt2)

        # --- Compute available_sizes from variant stock ---
        # A size is "available" if ANY variant with that size has available=True
        variants: list[dict[str, Any]] = product_data.get("variants", [])
        available_size_set: set[str] = set()

        for variant in variants:
            if not variant.get("available", False):
                continue  # this variant is out of stock — skip

            # Determine which option slot holds the size value
            if size_option_position == 1:
                size_val = str(variant.get("option1", "") or "").strip()
            elif size_option_position == 2:
                size_val = str(variant.get("option2", "") or "").strip()
            elif size_option_position == 3:
                size_val = str(variant.get("option3", "") or "").strip()
            else:
                # fallback: option2 is usually size when no explicit position
                size_val = str(variant.get("option2", "") or "").strip()
                if not size_val:
                    size_val = str(variant.get("option1", "") or "").strip()

            if size_val and size_val.lower() != "default title":
                available_size_set.add(size_val)

        # Preserve original order from sizes list
        available_sizes = [s for s in sizes if s in available_size_set]
        # Add any available sizes not in the original list (edge case)
        for s in available_size_set:
            if s not in available_sizes:
                available_sizes.append(s)

        return sizes, available_sizes, colors

    # ------------------------------------------------------------------
    # Demographic inference
    # ------------------------------------------------------------------

    def _determine_demographic(
        self,
        product_data: dict[str, Any],
        category: CategoryConfig | None,
    ) -> str:
        """Infer the target demographic for a product.

        Priority:
        1. Keywords in ``product_type`` and ``tags`` (to override brand misclassifications).
        2. Explicit ``category.demographic`` from config.
        3. Empty string (unclassified).
        """
        product_type: str = (product_data.get("product_type") or "").lower()
        tags_raw = product_data.get("tags", [])
        if isinstance(tags_raw, str):
            tags_raw = [t.strip() for t in tags_raw.split(",")]
        tags_lower: list[str] = [t.lower() for t in tags_raw]

        searchable: list[str] = [product_type] + tags_lower

        # 1) Keyword scan across product_type + tags (strongest signal)
        for token in searchable:
            words = set(token.split())
            if words & _DEMO_WOMEN:
                return "Women"
            if words & _DEMO_MEN:
                return "Men"
            if words & _DEMO_KIDS:
                return "Kids"

        # 2) Category-level override (fallback if product has no specific tags)
        if category and category.demographic:
            return category.demographic

        # 3) Unknown
        return ""

    # ------------------------------------------------------------------
    # Optional: body_html cleaner (for future enrichment / description)
    # ------------------------------------------------------------------

    @staticmethod
    def _clean_body_html(body_html: str) -> str:
        """Strip HTML tags from a Shopify ``body_html`` field, returning
        plain text.  Useful for search indexing or description enrichment."""
        if not body_html:
            return ""
        soup = BeautifulSoup(body_html, "html.parser")
        return soup.get_text(separator=" ", strip=True)
