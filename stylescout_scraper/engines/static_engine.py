"""
Class B Engine — Magento / Semi-Structured (Static/SSR)
=======================================================
For brands built on Magento, Salesforce Commerce Cloud (SFCC) lite,
or any platform that serves fully rendered product listing HTML without
requiring JavaScript execution.

Currently targets:
    • Khaadi  (Magento / SFCC hybrid)
    • Bareeze (Magento 2)

All CSS / XPath selectors are config-driven — the engine itself contains
zero brand-specific logic.  Pagination follows a ``next_page`` selector
link until exhausted or ``max_pages`` is reached.
"""

from __future__ import annotations

import asyncio
import logging
from urllib.parse import urljoin, urlparse
from typing import Any

import aiohttp
from parsel import Selector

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


class StaticEngine(BaseBrandScraper):
    """Class B Engine: Magento / Semi-Structured (Static/SSR)

    Fetches raw HTML via ``aiohttp``, parses with ``parsel``
    (Scrapy's standalone selector engine).  Every CSS/XPath pattern
    is read from the brand JSON config — zero hard-coded selectors.
    """

    # ------------------------------------------------------------------
    # Engine identity
    # ------------------------------------------------------------------

    @property
    def engine_type(self) -> str:  # noqa: D401
        return "static"

    # ------------------------------------------------------------------
    # Public entry-point
    # ------------------------------------------------------------------

    async def scrape(self) -> list[ScrapedProduct]:
        """Scrape all configured categories via static HTML fetching.

        For each category:
        1. Fetch the listing page HTML.
        2. Parse product cards using config-driven selectors.
        3. Follow ``next_page`` links (if defined) up to ``max_pages``.
        4. Respect ``rate_limit_seconds`` between requests.
        """

        all_products: list[ScrapedProduct] = []

        headers: dict[str, str] = {
            "User-Agent": _USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        }
        timeout = aiohttp.ClientTimeout(total=_REQUEST_TIMEOUT_SECONDS)

        async with aiohttp.ClientSession(headers=headers, timeout=timeout) as session:
            if not self.config.categories:
                self.logger.warning(
                    "No categories configured for %s — nothing to scrape",
                    self.config.brand_name,
                )
                return all_products

            for category in self.config.categories:
                self.logger.info(
                    "Scraping category: %s (tags: %s)",
                    category.url,
                    ", ".join(category.tags) if category.tags else "none",
                )

                try:
                    products = await self._scrape_category(session, category)
                    all_products.extend(products)
                except BrandScraperException as exc:
                    self.logger.error(
                        "Failed to scrape category %s: %s",
                        category.url,
                        exc,
                    )
                    # Continue with remaining categories
                    continue

        self.logger.info(
            "Finished %s — total products scraped: %d",
            self.config.brand_name,
            len(all_products),
        )
        return all_products

    # ------------------------------------------------------------------
    # Category-level scraping (handles pagination loop)
    # ------------------------------------------------------------------

    async def _scrape_category(
        self,
        session: aiohttp.ClientSession,
        category: CategoryConfig,
    ) -> list[ScrapedProduct]:
        """Scrape a single category, following pagination links until
        exhausted or ``max_pages`` is reached."""

        products: list[ScrapedProduct] = []
        max_pages: int = self.config.pagination.max_pages or 20
        current_url: str | None = category.url
        page_num: int = 0

        while current_url and page_num < max_pages:
            page_num += 1

            self.logger.info(
                "Fetching page %d: %s",
                page_num,
                current_url,
            )

            html = await self._fetch_page_html(session, current_url)
            page_products = self._parse_listing_page(html, category)
            products.extend(page_products)

            self.logger.info(
                "Page %d: +%d products (total: %d)",
                page_num,
                len(page_products),
                len(products),
            )

            # Attempt to find the next page link
            next_url = self._extract_next_page(html)

            if next_url:
                # Resolve relative URLs against the current page
                next_url = urljoin(current_url, next_url)

                # Guard against infinite loops — stop if we get the same URL
                if next_url == current_url:
                    self.logger.info("Next-page URL is identical — stopping")
                    break

                current_url = next_url
            else:
                # No next page link found — end of category
                current_url = None

            # Rate limit between page requests
            if current_url and self.config.rate_limit_seconds:
                await asyncio.sleep(self.config.rate_limit_seconds)

        return products

    # ------------------------------------------------------------------
    # HTML fetching
    # ------------------------------------------------------------------

    async def _fetch_page_html(
        self,
        session: aiohttp.ClientSession,
        url: str,
    ) -> str:
        """Fetch a single page and return its HTML body as a string.

        Raises domain-specific exceptions on HTTP errors.
        """

        try:
            async with session.get(url) as resp:
                if resp.status == 429:
                    retry_after = resp.headers.get("Retry-After", "60")
                    raise RateLimitException(
                        brand_id=self.brand.slug,
                        status_code=429,
                        retry_after=float(retry_after) if retry_after.isdigit() else 60.0
                    )

                if resp.status != 200:
                    body_preview = (await resp.text())[:300]
                    raise BrandScraperException(
                        self.config.brand_id, f"HTTP {resp.status} on {url}: {body_preview}"
                    )

                return await resp.text()

        except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
            raise BrandScraperException(
                self.config.brand_id, f"Network error fetching {url}: {exc}"
            ) from exc

    # ------------------------------------------------------------------
    # HTML → products
    # ------------------------------------------------------------------

    def _parse_listing_page(
        self,
        html: str,
        category: CategoryConfig,
    ) -> list[ScrapedProduct]:
        """Parse a listing page HTML string and return product data.

        Uses ``parsel.Selector`` with CSS selectors from
        ``self.config.selectors``.

        Raises :class:`SelectorNotFoundException` if the product-card
        selector matches zero elements (likely means the page structure
        changed).
        """

        sel = Selector(text=html)
        selectors = self.config.selectors

        # --- Locate product cards ---
        cards = sel.css(selectors.product_card)

        if not cards:
            raise SelectorNotFoundException(
                f"Product-card selector '{selectors.product_card}' "
                f"matched 0 elements on {category.url}"
            )

        products: list[ScrapedProduct] = []

        for card in cards:
            try:
                product = self._parse_card(card, category)
                if product is not None:
                    products.append(product)
            except Exception as exc:  # noqa: BLE001
                # Log and continue — one broken card shouldn't kill the batch
                self.logger.warning("Skipping malformed product card: %s", exc)

        return products

    def _parse_card(
        self,
        card: Selector,
        category: CategoryConfig,
    ) -> ScrapedProduct | None:
        """Extract product data from a single product card element.

        Returns ``None`` if essential fields (title, link) are missing.
        """

        selectors = self.config.selectors

        def _extract_text(sel: Selector, css_sel: str) -> str:
            if "::" in css_sel:
                return (sel.css(css_sel).get() or "").strip()
            elements = sel.css(css_sel)
            if not elements:
                return ""
            return "".join(elements[0].css("::text").getall()).strip()

        # --- Title ---
        raw_title: str = _extract_text(card, selectors.title)
        if not raw_title:
            self.logger.debug("Card missing title — skipping")
            return None

        # --- Link / URL ---
        raw_link: str = (card.css(selectors.link).get() or "").strip()
        if not raw_link:
            self.logger.debug("Card missing link — skipping: %s", raw_title)
            return None

        product_url = self._build_product_url(raw_link)

        # --- Prices ---
        raw_current_price: str = _extract_text(card, selectors.price)
        raw_original_price: str = ""
        if selectors.original_price:
            raw_original_price = _extract_text(card, selectors.original_price)

        # --- Image ---
        image_urls: list[str] = []
        if selectors.image:
            raw_images = card.css(selectors.image).getall()
            for img_src in raw_images:
                img_src = img_src.strip()
                if img_src:
                    # Handle protocol-relative URLs
                    if img_src.startswith("//"):
                        img_src = f"https:{img_src}"
                    elif img_src.startswith("/"):
                        img_src = urljoin(self.config.base_url, img_src)
                    image_urls.append(img_src)

        # --- Category tags ---
        category_tags: list[str] = list(category.tags) if category.tags else []

        # --- Demographic ---
        demographic: str = category.demographic or ""

        # --- Description ---
        description: str = ""
        if selectors.description:
            description = "\n".join(card.css(selectors.description).getall()).strip()

        # --- In-Stock Status ---
        in_stock: bool = True
        if selectors.in_stock:
            # Typically a string like "Out of stock" or a specific class
            in_stock_text = (card.css(selectors.in_stock).get() or "").lower()
            if "out of stock" in in_stock_text or "sold out" in in_stock_text:
                in_stock = False

        return self._normalize(
            raw_brand_id=self.config.brand_id,
            raw_title=raw_title,
            raw_current_price=raw_current_price,
            raw_original_price=raw_original_price,
            raw_sku="",  # SKU is usually only on PDP, not listing cards
            product_url=product_url,
            image_urls=image_urls,
            sizes=[],  # Sizes require PDP fetch — not available on listing pages
            available_sizes=[],  # Static scrapers don't parse stock-per-size yet
            colors=[],  # Same for colours
            category_tags=category_tags,
            gender=demographic,
            description=description,
            in_stock=in_stock,
        )

    # ------------------------------------------------------------------
    # Pagination
    # ------------------------------------------------------------------

    def _extract_next_page(self, html: str) -> str | None:
        """Look for a ``next_page`` link using the configured selector.

        Returns an absolute or relative URL string, or ``None`` if no
        next-page link exists (end of pagination).
        """

        next_selector: str = self.config.selectors.next_page
        if not next_selector:
            # No pagination selector configured — single-page category
            return None

        sel = Selector(text=html)
        next_url: str | None = sel.css(next_selector).get()

        if next_url:
            next_url = next_url.strip()

        return next_url if next_url else None
