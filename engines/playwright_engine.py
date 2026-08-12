"""
Class C Engine — Enterprise Heavyweight (Playwright)
=====================================================
Full browser automation for sites with heavy client-side rendering,
anti-bot protections, or SFCC / Demandware platforms that rely on
XHR-based product search APIs.

Currently targets:
    • Sapphire (SFCC / Demandware)
    • Hopscotch (custom / unknown platform)

Three-tier extraction strategy (tried in order):
1. **XHR interception** — capture SFCC ``Search-Show`` API responses
   and parse the structured JSON directly.
2. **__NEXT_DATA__ extraction** — for Next.js storefronts, pull the
   server-side props from the embedded ``<script id="__NEXT_DATA__">`` tag.
3. **DOM fallback** — parse the fully hydrated DOM HTML with ``parsel``
   selectors (same approach as :class:`StaticEngine`).

The ``BrowserContext`` is managed externally by the orchestrator — this
engine never launches a browser; it only creates pages from the shared
context.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from typing import Any
from urllib.parse import urljoin

from playwright.async_api import BrowserContext, Page, Response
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

_MAX_NEXT_DATA_DEPTH: int = 8  # Maximum recursion depth for __NEXT_DATA__ tree walk
_NAV_TIMEOUT_MS: int = 30_000  # Playwright navigation timeout


class PlaywrightEngine(BaseBrandScraper):
    """Class C Engine: Enterprise Heavyweight (Playwright)

    Full browser automation for sites with heavy client-side rendering,
    anti-bot protections, or SFCC/Demandware platforms.
    """

    # ------------------------------------------------------------------
    # Construction & context management
    # ------------------------------------------------------------------

    def __init__(
        self,
        config: BrandConfig,
        browser_context: BrowserContext | None = None,
    ) -> None:
        super().__init__(config)
        self._browser_context: BrowserContext | None = browser_context
        # Store intercepted XHR responses as (url, parsed_json) tuples
        self._captured_responses: list[tuple[str, dict[str, Any]]] = []

    def set_browser_context(self, context: BrowserContext) -> None:
        """Set the shared browser context (managed by the orchestrator).

        This allows the orchestrator to create one browser instance and
        share it across multiple Class C brand scrapers.
        """
        self._browser_context = context

    # ------------------------------------------------------------------
    # Engine identity
    # ------------------------------------------------------------------

    @property
    def engine_type(self) -> str:  # noqa: D401
        return "playwright"

    # ------------------------------------------------------------------
    # Public entry-point
    # ------------------------------------------------------------------

    async def scrape(self) -> list[ScrapedProduct]:
        """Scrape all categories using Playwright browser automation.

        For each category the engine attempts three extraction methods
        in order:
        1. XHR interception (SFCC ``Search-Show`` JSON)
        2. ``__NEXT_DATA__`` embedded JSON
        3. Hydrated DOM parsing with ``parsel``

        Products are deduplicated by URL before returning.
        """

        if self._browser_context is None:
            raise BrandScraperException(
                f"BrowserContext not set for {self.config.brand_name}. "
                "Call set_browser_context() before scrape()."
            )

        all_products: list[ScrapedProduct] = []

        # Create a single page for this brand (reused across categories)
        page: Page = await self._browser_context.new_page()

        try:
            for category in (self.config.categories or []):
                self.logger.info(
                    "Scraping category: %s (tags: %s)",
                    category.url,
                    ", ".join(category.tags) if category.tags else "none",
                )

                try:
                    products = await self._scrape_category(page, category)
                    all_products.extend(products)
                except Exception as exc:  # noqa: BLE001
                    self.logger.error(
                        "Failed to scrape category %s: %s",
                        category.url,
                        exc,
                    )
                    # Continue with remaining categories
                    continue

                # Rate limit between categories
                if self.config.rate_limit_seconds:
                    await asyncio.sleep(self.config.rate_limit_seconds)

        finally:
            await page.close()

        # Deduplicate across all categories
        all_products = self._deduplicate(all_products)

        self.logger.info(
            "Finished %s — total products scraped: %d",
            self.config.brand_name,
            len(all_products),
        )
        return all_products

    # ------------------------------------------------------------------
    # Category-level orchestration
    # ------------------------------------------------------------------

    async def _scrape_category(
        self,
        page: Page,
        category: CategoryConfig,
    ) -> list[ScrapedProduct]:
        """Scrape a single category with the three-tier extraction strategy."""

        # Clear previously captured responses for this category
        self._captured_responses.clear()

        # --- 1. Set up XHR interception ---
        await self._setup_interception(page)

        # --- 2. Navigate to the category URL ---
        self.logger.info("Navigating to: %s", category.url)

        try:
            await page.goto(
                category.url,
                wait_until="networkidle",
                timeout=_NAV_TIMEOUT_MS,
            )
        except Exception as exc:
            self.logger.warning(
                "Navigation did not reach networkidle for %s: %s — continuing anyway",
                category.url,
                exc,
            )

        # --- 3. Wait for the wait_for_selector if configured ---
        wait_selector = self.config.playwright_options.wait_for_selector
        if wait_selector:
            try:
                await page.wait_for_selector(wait_selector, timeout=10_000)
            except Exception:
                self.logger.warning(
                    "wait_for_selector '%s' timed out — continuing",
                    wait_selector,
                )

        # --- 4. Scroll to trigger lazy-loaded content ---
        await self._scroll_page(page)

        # --- 5. Try extraction methods in priority order ---
        products: list[ScrapedProduct] = []

        # Method 1: XHR interception (SFCC / API responses)
        if self._captured_responses:
            self.logger.info(
                "Attempting XHR extraction (%d captured responses)",
                len(self._captured_responses),
            )
            products = await self._try_xhr_extraction(category)

            if products:
                self.logger.info(
                    "XHR extraction succeeded: %d products",
                    len(products),
                )
                return products

        # Method 2: __NEXT_DATA__ embedded JSON
        self.logger.info("Attempting __NEXT_DATA__ extraction")
        products = await self._try_next_data_extraction(page, category)

        if products:
            self.logger.info(
                "__NEXT_DATA__ extraction succeeded: %d products",
                len(products),
            )
            return products

        # Method 3: DOM fallback with parsel
        self.logger.info("Falling back to DOM parsing")
        
        # DEBUG: Take a screenshot to see if Cloudflare is blocking us
        import os
        os.makedirs("output", exist_ok=True)
        screenshot_path = f"output/debug_{self.config.brand_id}.png"
        html_path = f"output/debug_{self.config.brand_id}.html"
        await page.screenshot(path=screenshot_path)
        
        html = await page.content()
        with open(html_path, "w", encoding="utf-8") as f:
            f.write(html)
            
        self.logger.info(f"Saved debug screenshot and HTML to {screenshot_path}")
        products = self._parse_dom_fallback(html, category)

        self.logger.info(
            "DOM fallback produced: %d products",
            len(products),
        )
        return products

    # ------------------------------------------------------------------
    # XHR response interception
    # ------------------------------------------------------------------

    async def _setup_interception(self, page: Page) -> None:
        """Register a response listener that captures JSON API responses
        matching any of the configured ``intercept_patterns``.

        Patterns are checked via substring match against the response URL.
        For SFCC stores, typical patterns include ``'Search-Show'`` and
        ``'ProductSearch'``.
        """

        patterns: list[str] = (
            self.config.playwright_options.intercept_patterns or []
        )

        if not patterns:
            return

        async def _on_response(response: Response) -> None:
            url: str = response.url

            # Check if this response URL matches any intercept pattern
            if not any(pattern in url for pattern in patterns):
                return

            # Only capture JSON responses
            content_type: str = response.headers.get("content-type", "")
            if "json" not in content_type and "javascript" not in content_type:
                return

            try:
                body: dict[str, Any] = await response.json()
                self._captured_responses.append((url, body))
                self.logger.debug("Captured XHR response: %s", url)
            except Exception as exc:  # noqa: BLE001
                self.logger.debug(
                    "Failed to parse XHR response as JSON from %s: %s",
                    url,
                    exc,
                )

        page.on("response", _on_response)

    # ------------------------------------------------------------------
    # Scrolling
    # ------------------------------------------------------------------

    async def _scroll_page(self, page: Page) -> None:
        """Scroll the page to trigger lazy-loaded product tiles.

        Uses ``scroll_count`` and ``scroll_delay_ms`` from the
        Playwright options config.
        """

        scroll_count: int = self.config.playwright_options.scroll_count or 5
        scroll_delay_ms: int = self.config.playwright_options.scroll_delay_ms or 800

        for i in range(scroll_count):
            await page.evaluate("window.scrollBy(0, window.innerHeight)")
            await asyncio.sleep(scroll_delay_ms / 1000.0)

        # Scroll back to top to reset viewport (some sites load more on up-scroll)
        await page.evaluate("window.scrollTo(0, 0)")
        await asyncio.sleep(0.3)

    # ------------------------------------------------------------------
    # Method 1: XHR / SFCC JSON extraction
    # ------------------------------------------------------------------

    async def _try_xhr_extraction(
        self,
        category: CategoryConfig,
    ) -> list[ScrapedProduct]:
        """Parse captured XHR responses looking for SFCC-style product
        search results.

        Expected SFCC JSON structure::

            {
                "productSearch": {
                    "hits": [
                        {
                            "productId": "...",
                            "productName": "...",
                            "price": {
                                "sales": {"value": 3990},
                                "list":  {"value": 5990}
                            },
                            "images": {
                                "large": [{"url": "..."}]
                            }
                        }
                    ]
                }
            }

        The method also handles flatter structures where hits live
        directly under ``hits`` or ``products`` keys.
        """

        products: list[ScrapedProduct] = []

        for url, body in self._captured_responses:
            hits: list[dict[str, Any]] = []

            # Try multiple common JSON paths for product arrays
            if isinstance(body, dict):
                # SFCC canonical path
                product_search = body.get("productSearch", {})
                if isinstance(product_search, dict):
                    hits = product_search.get("hits", [])

                # Fallback flat paths
                if not hits:
                    hits = body.get("hits", [])
                if not hits:
                    hits = body.get("products", [])
                if not hits:
                    hits = body.get("data", {}).get("products", []) if isinstance(body.get("data"), dict) else []

            if not isinstance(hits, list):
                continue

            for hit in hits:
                if not isinstance(hit, dict):
                    continue

                try:
                    product = self._parse_sfcc_hit(hit, category)
                    if product is not None:
                        products.append(product)
                except Exception as exc:  # noqa: BLE001
                    self.logger.warning(
                        "Skipping SFCC hit: %s", exc
                    )

        return products

    def _parse_sfcc_hit(
        self,
        hit: dict[str, Any],
        category: CategoryConfig,
    ) -> ScrapedProduct | None:
        """Parse a single SFCC product hit into a :class:`ScrapedProduct`."""

        # --- Product ID / Name ---
        product_id: str = str(hit.get("productId") or hit.get("id") or "")
        product_name: str = str(hit.get("productName") or hit.get("name") or hit.get("title") or "")

        if not product_name:
            return None

        # --- Prices ---
        raw_current_price: str = ""
        raw_original_price: str = ""

        price_data = hit.get("price", {})
        if isinstance(price_data, dict):
            # SFCC nested price structure
            sales = price_data.get("sales", {})
            list_price = price_data.get("list", {})

            if isinstance(sales, dict) and sales.get("value") is not None:
                raw_current_price = str(sales["value"])
            if isinstance(list_price, dict) and list_price.get("value") is not None:
                raw_original_price = str(list_price["value"])

            # Only keep original if it differs from current
            if raw_current_price == raw_original_price:
                raw_original_price = ""
        elif isinstance(price_data, (int, float)):
            raw_current_price = str(price_data)

        # Fallback price keys
        if not raw_current_price:
            raw_current_price = str(hit.get("salePrice", hit.get("price", "")))

        # --- Images ---
        image_urls: list[str] = []
        images_data = hit.get("images", {})

        if isinstance(images_data, dict):
            # SFCC: images.large[].url or images.small[].url
            for size_key in ("large", "medium", "small", "tile"):
                img_list = images_data.get(size_key, [])
                if isinstance(img_list, list):
                    for img in img_list:
                        if isinstance(img, dict) and img.get("url"):
                            image_urls.append(img["url"])
                    if image_urls:
                        break  # Use the highest-resolution available
        elif isinstance(images_data, list):
            for img in images_data:
                if isinstance(img, dict) and img.get("url"):
                    image_urls.append(img["url"])
                elif isinstance(img, str):
                    image_urls.append(img)

        # Also check for a top-level imageUrl
        if not image_urls and hit.get("imageUrl"):
            image_urls.append(str(hit["imageUrl"]))

        # --- Product URL ---
        raw_url: str = str(hit.get("url") or hit.get("productUrl") or hit.get("link") or "")
        product_url = self._build_product_url(raw_url) if raw_url else ""

        # --- Sizes & Colours ---
        sizes: list[str] = []
        colors: list[str] = []

        # SFCC variationAttributes
        var_attrs = hit.get("variationAttributes", [])
        if isinstance(var_attrs, list):
            for attr in var_attrs:
                if not isinstance(attr, dict):
                    continue
                attr_id = str(attr.get("attributeId") or attr.get("id") or "").lower()
                values = attr.get("values", [])
                display_values = [
                    str(v.get("displayValue") or v.get("value") or "")
                    for v in values
                    if isinstance(v, dict)
                ]
                display_values = [v for v in display_values if v]

                if attr_id in {"size", "sizes"}:
                    sizes = display_values
                elif attr_id in {"color", "colour", "colors", "colours"}:
                    colors = display_values

        # --- Category tags ---
        category_tags: list[str] = list(category.tags) if category.tags else []

        # --- Demographic ---
        demographic: str = category.demographic or ""

        # --- Description ---
        description: str = str(hit.get("shortDescription") or hit.get("longDescription") or hit.get("description") or "")

        # --- In-Stock Status ---
        in_stock: bool = True
        inventory = hit.get("inventory", {})
        if isinstance(inventory, dict):
            orderable = inventory.get("orderable")
            if orderable is not None:
                in_stock = bool(orderable)

        # --- SKU ---
        raw_sku: str = str(hit.get("sku") or hit.get("masterId") or "")

        return self._normalize(
            raw_brand_id=product_id,
            raw_title=product_name,
            raw_current_price=raw_current_price,
            raw_original_price=raw_original_price,
            raw_sku=raw_sku,
            product_url=product_url,
            image_urls=image_urls,
            sizes=sizes,
            available_sizes=[],
            colors=colors,
            category_tags=category_tags,
            gender=demographic,
            description=description,
            in_stock=in_stock,
        )

    # ------------------------------------------------------------------
    # Method 2: __NEXT_DATA__ extraction
    # ------------------------------------------------------------------

    async def _try_next_data_extraction(
        self,
        page: Page,
        category: CategoryConfig,
    ) -> list[ScrapedProduct]:
        """Extract products from Next.js ``__NEXT_DATA__`` server-side props.

        The method:
        1. Evaluates JS to find the ``<script id="__NEXT_DATA__">`` tag.
        2. Parses the JSON content.
        3. Recursively walks the tree looking for objects that resemble
           products (have 'name'/'title' AND 'price'/'sku' fields).
        """

        try:
            raw_json: str | None = await page.evaluate("""
                () => {
                    const el = document.getElementById('__NEXT_DATA__');
                    return el ? el.textContent : null;
                }
            """)
        except Exception as exc:
            self.logger.debug("Failed to extract __NEXT_DATA__: %s", exc)
            return []

        if not raw_json:
            return []

        try:
            data: dict[str, Any] = json.loads(raw_json)
        except json.JSONDecodeError as exc:
            self.logger.debug("Invalid JSON in __NEXT_DATA__: %s", exc)
            return []

        # Recursively find product-like objects
        product_dicts: list[dict[str, Any]] = []
        self._walk_json_tree(data, product_dicts, depth=0)

        if not product_dicts:
            return []

        self.logger.info(
            "Found %d product-like objects in __NEXT_DATA__",
            len(product_dicts),
        )

        products: list[ScrapedProduct] = []
        for obj in product_dicts:
            try:
                product = self._parse_next_data_product(obj, category)
                if product is not None:
                    products.append(product)
            except Exception as exc:  # noqa: BLE001
                self.logger.debug("Skipping __NEXT_DATA__ product: %s", exc)

        return products

    def _walk_json_tree(
        self,
        node: Any,
        results: list[dict[str, Any]],
        depth: int,
    ) -> None:
        """Recursively walk a JSON tree to find product-like objects.

        A "product-like" object is a dict that contains BOTH:
        - A name/title field (``name``, ``title``, ``productName``)
        - A price/sku indicator (``price``, ``sku``, ``salePrice``, ``mrp``)

        We cap recursion at ``_MAX_NEXT_DATA_DEPTH`` to avoid blowing
        the stack on deeply nested data.
        """

        if depth > _MAX_NEXT_DATA_DEPTH:
            return

        if isinstance(node, dict):
            # Check if this dict looks like a product
            name_keys = {"name", "title", "productName", "product_name"}
            price_keys = {"price", "sku", "salePrice", "sale_price", "mrp", "amount"}

            has_name = any(k in node for k in name_keys)
            has_price = any(k in node for k in price_keys)

            if has_name and has_price:
                results.append(node)
                # Don't recurse further into this product — avoid double-counting
                return

            # Recurse into values
            for value in node.values():
                self._walk_json_tree(value, results, depth + 1)

        elif isinstance(node, list):
            for item in node:
                self._walk_json_tree(item, results, depth + 1)

    def _parse_next_data_product(
        self,
        obj: dict[str, Any],
        category: CategoryConfig,
    ) -> ScrapedProduct | None:
        """Parse a product-like object found via ``__NEXT_DATA__`` tree walk."""

        # --- Name ---
        raw_title: str = str(
            obj.get("name")
            or obj.get("title")
            or obj.get("productName")
            or ""
        ).strip()

        if not raw_title:
            return None

        # --- ID ---
        product_id: str = str(
            obj.get("id")
            or obj.get("productId")
            or obj.get("sku")
            or ""
        )

        # --- Price ---
        raw_price: str = ""
        raw_original: str = ""

        price_val = obj.get("price")
        if isinstance(price_val, dict):
            # Nested price: {current: ..., original: ...}
            raw_price = str(
                price_val.get("current")
                or price_val.get("sale")
                or price_val.get("sales", {}).get("value", "")
                if isinstance(price_val.get("sales"), dict) else ""
            )
            raw_original = str(
                price_val.get("original")
                or price_val.get("list", {}).get("value", "")
                if isinstance(price_val.get("list"), dict) else ""
            )
        elif price_val is not None:
            raw_price = str(price_val)

        # Fallback price keys
        if not raw_price:
            raw_price = str(obj.get("salePrice") or obj.get("sale_price") or obj.get("mrp") or "")
        if not raw_original:
            raw_original = str(obj.get("originalPrice") or obj.get("original_price") or obj.get("compareAtPrice") or "")

        # Only keep original if it differs
        if raw_price == raw_original:
            raw_original = ""

        # --- URL ---
        raw_url: str = str(obj.get("url") or obj.get("href") or obj.get("slug") or "")
        product_url = self._build_product_url(raw_url) if raw_url else ""

        # --- Images ---
        image_urls: list[str] = []
        images = obj.get("images") or obj.get("image")
        if isinstance(images, list):
            for img in images:
                if isinstance(img, str) and img:
                    image_urls.append(img)
                elif isinstance(img, dict):
                    url = img.get("src") or img.get("url") or ""
                    if url:
                        image_urls.append(str(url))
        elif isinstance(images, str) and images:
            image_urls.append(images)

        # --- SKU ---
        raw_sku: str = str(obj.get("sku") or "")

        # --- Tags / demographic ---
        category_tags: list[str] = list(category.tags) if category.tags else []
        demographic: str = category.demographic or ""

        # --- Description ---
        description: str = str(obj.get("description") or obj.get("shortDescription") or "")

        # --- In-Stock Status ---
        in_stock: bool = True
        avail = obj.get("availableForSale") or obj.get("inStock") or obj.get("available")
        if avail is not None:
            in_stock = bool(avail)

        return self._normalize(
            raw_brand_id=product_id,
            raw_title=raw_title,
            raw_current_price=raw_price,
            raw_original_price=raw_original,
            raw_sku=raw_sku,
            product_url=product_url,
            image_urls=image_urls,
            sizes=[],  # __NEXT_DATA__ structure is too variable for reliable extraction
            colors=[],
            category_tags=category_tags,
            gender=demographic,
            description=description,
            in_stock=in_stock,
        )

    # ------------------------------------------------------------------
    # Method 3: DOM fallback
    # ------------------------------------------------------------------

    def _parse_dom_fallback(
        self,
        html: str,
        category: CategoryConfig,
    ) -> list[ScrapedProduct]:
        """Parse the fully rendered DOM HTML using ``parsel`` selectors.

        This mirrors the :class:`StaticEngine` approach but operates on
        Playwright's hydrated page content instead of a raw HTTP response.
        """

        sel = Selector(text=html)
        selectors = self.config.selectors

        # Locate product cards
        cards = sel.css(selectors.product_card)

        if not cards:
            self.logger.warning(
                "DOM fallback: product-card selector '%s' matched 0 elements",
                selectors.product_card,
            )
            return []

        products: list[ScrapedProduct] = []

        for card in cards:
            try:
                product = self._parse_dom_card(card, category)
                if product is not None:
                    products.append(product)
            except Exception as exc:  # noqa: BLE001
                self.logger.warning("Skipping malformed DOM card: %s", exc)

        return products

    def _parse_dom_card(
        self,
        card: Selector,
        category: CategoryConfig,
    ) -> ScrapedProduct | None:
        """Extract product data from a single DOM product card element."""

        selectors = self.config.selectors

        # --- Title ---
        raw_title: str = (card.css(selectors.title).get() or "").strip()
        if not raw_title:
            return None

        # --- Link / URL ---
        raw_link: str = (card.css(selectors.link).get() or "").strip()
        product_url = self._build_product_url(raw_link) if raw_link else ""

        # --- Prices ---
        raw_current_price: str = (card.css(selectors.price).get() or "").strip()
        raw_original_price: str = ""
        if selectors.original_price:
            raw_original_price = (
                card.css(selectors.original_price).get() or ""
            ).strip()

        # --- Image ---
        image_urls: list[str] = []
        if selectors.image:
            raw_images = card.css(selectors.image).getall()
            for img_src in raw_images:
                img_src = img_src.strip()
                if img_src:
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
            in_stock_text = (card.css(selectors.in_stock).get() or "").lower()
            if "out of stock" in in_stock_text or "sold out" in in_stock_text:
                in_stock = False

        return self._normalize(
            raw_brand_id="",
            raw_title=raw_title,
            raw_current_price=raw_current_price,
            raw_original_price=raw_original_price,
            raw_sku="",
            product_url=product_url,
            image_urls=image_urls,
            sizes=[],
            colors=[],
            category_tags=category_tags,
            gender=demographic,
            description=description,
            in_stock=in_stock,
        )

    # ------------------------------------------------------------------
    # Deduplication
    # ------------------------------------------------------------------

    @staticmethod
    def _deduplicate(products: list[ScrapedProduct]) -> list[ScrapedProduct]:
        """Remove duplicate products, keyed by ``product_url`` with a
        fallback to ``raw_title`` for products missing a URL.

        Preserves the first occurrence (insertion order).
        """

        seen: set[str] = set()
        unique: list[ScrapedProduct] = []

        for product in products:
            # Use product_url as primary dedup key, fall back to title
            key: str = product.product_url or product.raw_title
            if not key:
                # No usable key — keep the product (better to include dupes
                # than silently drop data)
                unique.append(product)
                continue

            if key not in seen:
                seen.add(key)
                unique.append(product)

        return unique
