"""
Class A Engine — Shopify Ecosystem (API-Driven)
================================================
Workhorse engine handling ~50/57 brands. Targets the public Shopify
``/products.json`` endpoint with async pagination and zero DOM parsing.

Implemented enhancements
------------------------
Pipeline architecture for robust color extraction and mapping:
- Case 1: Single color -> Skips variant_ids matching, maps all images.
- Case 2: Multi-color with variant_ids -> Maps correctly.
- Case 3: Multi-color without variant_ids -> Flags `color_needs_review`.
- Case 4: No color option -> Scans title/body for known colors.
- Case 5/6: Passes raw extracted colors exactly as found to normalizer.
"""

from __future__ import annotations

import asyncio
import logging
import os
import random
import re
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
from stylescout_scraper.core.normalizer import COLOR_MAP, SHADE_HEX
from stylescout_scraper.core.review_extractor import extract_reviews_from_html
import matplotlib.colors as mc

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

_USER_AGENT: str = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/120.0.0.0 Safari/537.36"
)

_REQUEST_TIMEOUT_SECONDS: int = 60

# Reviews are fetched via a separate, isolated pass (see _fetch_reviews_for_products
# below) — one extra GET per product against its own PDP. Bounded concurrency here
# is deliberately conservative to avoid hammering brand storefronts.
_DEFAULT_REVIEW_CONCURRENCY: int = 5
_DEFAULT_MAX_REVIEWS_PER_PRODUCT: int = 20

# Demographic keywords used for auto-detection from product metadata
_DEMO_WOMEN: set[str] = {"women", "woman", "womens", "women's", "ladies", "female"}
_DEMO_MEN: set[str] = {"men", "man", "mens", "men's", "male", "gents"}
_DEMO_KIDS: set[str] = {"kids", "kid", "children", "child", "boy", "boys", "girl", "girls", "junior", "infant", "baby"}

_DEFAULT_SIZE_ALIASES: frozenset[str] = frozenset({
    "size", "sizes", "taille", "saiz",
})
_DEFAULT_COLOR_ALIASES: frozenset[str] = frozenset({
    "color", "colour", "colors", "colours", "couleur", "shade", "colorway", "rang",
})

_TOKEN_SPLIT_RE: re.Pattern[str] = re.compile(r"[\s\-_/]+")

# Build a master list of all known color keywords for the text fallback (Case 4)
_KNOWN_COLOR_WORDS: set[str] = set(SHADE_HEX.keys())
for base_color, shades in COLOR_MAP.items():
    _KNOWN_COLOR_WORDS.add(base_color.lower())
    for shade in shades:
        _KNOWN_COLOR_WORDS.add(shade.lower())

# Build a set of XKCD colors for URL suffix extraction
_XKCD_COLORS: set[str] = {name.replace("xkcd:", "").lower() for name in mc.XKCD_COLORS.keys()}


class ShopifyEngine(BaseBrandScraper):
    """Class A Engine: Shopify Ecosystem (API-Driven)"""

    @property
    def engine_type(self) -> str:  # noqa: D401
        return "shopify"

    async def scrape(self) -> list[ScrapedProduct]:
        """Iterate through every configured category (or the global catalog)"""
        all_products: list[ScrapedProduct] = []

        headers: dict[str, str] = {
            "User-Agent": _USER_AGENT,
            "Accept": "application/json",
        }
        timeout = _REQUEST_TIMEOUT_SECONDS

        async with requests.AsyncSession(headers=headers, timeout=timeout, impersonate="chrome110") as session:
            import os
            
            valid_categories = []
            if not os.environ.get("FORCE_GLOBAL_SCRAPE"):
                for cat in (self.config.categories or []):
                    suffix = getattr(cat, "url_suffix", "")
                    if not suffix and getattr(cat, "url", ""):
                        full_url = cat.url
                        base = self.config.base_url.rstrip('/')
                        if full_url.startswith(base):
                            suffix = full_url[len(base):]
                    
                    if suffix:
                        # Case 5 enhancement: Exclude URL suffixes
                        exclude = self.config.exclude_url_suffixes or []
                        if any(suffix.startswith(excl) for excl in exclude):
                            self.logger.info("Skipping excluded collection: %s", suffix)
                            continue

                        cat.url_suffix = suffix
                        valid_categories.append(cat)

            if valid_categories:
                for category in valid_categories:
                    base_endpoint = f"{self.config.base_url.rstrip('/')}{category.url_suffix}/products.json"
                    self.logger.info("Scraping collection: %s", category.url_suffix)
                    products = await self._fetch_all_pages(session, base_endpoint, category)
                    if not products:
                        self.logger.warning(
                            "Collection '%s' returned 0 products — the collection handle likely "
                            "doesn't exist on the live site (config may need correcting)",
                            category.url_suffix,
                        )
                    all_products.extend(products)
            else:
                base_endpoint = f"{self.config.base_url.rstrip('/')}/products.json"
                self.logger.info("Scraping global catalog: %s", base_endpoint)
                products = await self._fetch_all_pages(session, base_endpoint, None)
                all_products.extend(products)

            # Reviews are a distinct, best-effort pass over each product's own
            # page — kept fully separate from color/variant parsing above.
            if self._reviews_enabled():
                await self._fetch_reviews_for_products(session, all_products)

        self.logger.info("Finished %s — total products scraped: %d", self.config.brand_name, len(all_products))
        return all_products

    # ------------------------------------------------------------------
    # Reviews (isolated pass — does not touch color/variant parsing)
    # ------------------------------------------------------------------

    def _reviews_enabled(self) -> bool:
        """Whether review scraping should run for this brand.

        Paused globally for now: reviews are off by default for every brand
        unless explicitly turned back on via the ``SCRAPE_REVIEWS=true`` env
        var or a brand config's ``extra.scrape_reviews: true``. Never affects
        color extraction either way.
        """
        env_flag = os.environ.get("SCRAPE_REVIEWS", "").strip().lower()
        if env_flag == "true":
            return True
        if env_flag == "false":
            return False
        return bool((self.config.extra or {}).get("scrape_reviews", False))

    async def _fetch_reviews_for_products(
        self, session: requests.AsyncSession, products: list[ScrapedProduct]
    ) -> None:
        """Fetch each product's own page once and attach any reviews found.

        Runs with bounded concurrency, wraps every fetch in a try/except so a
        single broken PDP never aborts the batch, and simply leaves
        ``product.reviews`` as an empty list when nothing is found or the
        request fails. Mutates the ``ScrapedProduct`` objects in place.
        """
        targets = [p for p in products if p.product_url]
        if not targets:
            return

        concurrency = int((self.config.extra or {}).get("review_concurrency", _DEFAULT_REVIEW_CONCURRENCY))
        max_reviews = int((self.config.extra or {}).get("max_reviews_per_product", _DEFAULT_MAX_REVIEWS_PER_PRODUCT))
        semaphore = asyncio.Semaphore(max(1, concurrency))

        self.logger.info("Fetching reviews for %d product(s) [concurrency=%d]...", len(targets), concurrency)

        async def _fetch_one(product: ScrapedProduct) -> None:
            async with semaphore:
                try:
                    # Small jitter so bursts don't line up exactly with the semaphore size.
                    await asyncio.sleep(random.uniform(0.1, 0.5))
                    # Override the session's default "Accept: application/json" (set up
                    # for the products.json calls) since this is a plain HTML PDP fetch.
                    resp = await session.get(
                        product.product_url,
                        headers={"Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8"},
                    )
                    if resp.status_code != 200:
                        return
                    result = extract_reviews_from_html(resp.text, max_reviews=max_reviews)
                    product.reviews = result["reviews"]
                    product.review_count = result["review_count"]
                    product.average_rating = result["average_rating"]
                    product.review_extraction_method = result["method"]
                except Exception as exc:  # noqa: BLE001 - one bad product must never kill the run
                    self.logger.debug("Review fetch failed for %s: %s", product.product_url, exc)

        await asyncio.gather(*(_fetch_one(p) for p in targets), return_exceptions=True)

        found = sum(1 for p in targets if p.reviews or p.review_count)
        self.logger.info("Reviews: found data for %d/%d product(s)", found, len(targets))

    async def _fetch_all_pages(self, session: requests.AsyncSession, base_endpoint: str, category: CategoryConfig | None) -> list[ScrapedProduct]:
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
                        self.logger.warning("Rate limit hit. Retrying in %.1fs...", wait_time)
                        await asyncio.sleep(wait_time)
                        retries += 1
                    else:
                        raise
                except PaginationExhaustedException:
                    break

            if not data and not success:
                break

            raw_products: list[dict[str, Any]] = data.get("products", [])

            if not raw_products:
                break

            page_items: list[ScrapedProduct] = []
            for product_data in raw_products:
                try:
                    parsed = self._parse_product(product_data, category)
                    page_items.append(parsed)
                except Exception as exc:  # noqa: BLE001
                    self.logger.warning("Skipping product id=%s: %s", product_data.get("id", "?"), exc)

            products.extend(page_items)
            self.logger.info("Page %d: +%d products", page_num, len(page_items))

            if self.config.rate_limit_seconds and page_num < max_pages:
                await asyncio.sleep(self.config.rate_limit_seconds + random.uniform(1.5, 3.5))

        return products

    async def _fetch_page(self, session: requests.AsyncSession, url: str) -> dict[str, Any]:
        try:
            resp = await session.get(url)
            if resp.status_code == 429:
                retry_after = resp.headers.get("Retry-After", "60")
                raise RateLimitException(self.config.brand_id, 429, float(retry_after) if retry_after.isdigit() else 60.0)
            if resp.status_code == 404:
                raise PaginationExhaustedException(f"404 on {url}")
            if resp.status_code != 200:
                raise BrandScraperException(f"HTTP {resp.status_code} on {url}: {resp.text[:300]}")
            return resp.json()
        except Exception as exc:
            raise BrandScraperException(f"Network error fetching {url}: {exc}") from exc

    def _parse_product(self, product_data: dict[str, Any], category: CategoryConfig | None) -> ScrapedProduct:
        # Identity
        shopify_product_id: str = str(product_data.get("id", "") or "")
        handle: str = product_data.get("handle", "") or ""
        vendor: str = product_data.get("vendor", "") or ""
        product_type_str: str = product_data.get("product_type", "") or ""

        # Basic fields
        title: str = product_data.get("title", "") or ""
        description: str = self._clean_body_html(product_data.get("body_html", ""))
        
        tags: list[str] = product_data.get("tags", [])
        if isinstance(tags, str):
            tags = [t.strip() for t in tags.split(",") if t.strip()]

        # Variants & SKUs
        variants: list[dict[str, Any]] = product_data.get("variants", [])
        first_variant: dict[str, Any] = variants[0] if variants else {}

        raw_price: str = str(first_variant.get("price", "0"))
        raw_compare: str = str(first_variant.get("compare_at_price", "") or "")
        raw_sku: str = str(first_variant.get("sku", "") or "")

        all_skus: list[str] = []
        seen_skus: set[str] = set()
        for v in variants:
            sku = str(v.get("sku", "") or "").strip()
            if sku and sku not in seen_skus:
                seen_skus.add(sku)
                all_skus.append(sku)

        current_price_val = safe_float(raw_price)
        compare_price_val = safe_float(raw_compare)
        raw_original_price = raw_compare if compare_price_val and compare_price_val != current_price_val else ""

        # Images
        images_data: list[dict[str, Any]] = product_data.get("images", [])
        image_urls: list[str] = [img.get("src", "") for img in images_data if img.get("src")]

        # Sizes
        sizes, available_sizes, size_opt_pos = self._extract_sizes(product_data)

        # ---------------------------------------------------------
        # COLOR PIPELINE (Handles Cases 1 through 6)
        # ---------------------------------------------------------
        
        color_extraction_method = ""
        color_needs_review = False
        
        # Step 1: Extract from options/variants (Cases 1 & 2)
        colors, color_opt_pos = self._extract_colors_from_options(product_data)
        
        if colors:
            color_extraction_method = "option_text"
        else:
            # Step 2: URL Suffix Fallback using XKCD colors
            url_color = None
            if handle:
                handle_parts = handle.split("-")
                if len(handle_parts) > 1:
                    last_word = handle_parts[-1].lower()
                    if last_word in _XKCD_COLORS:
                        url_color = last_word.title()
            
            if url_color:
                colors = [url_color]
                color_extraction_method = "url_suffix"
            else:
                # Step 3: Fallback to text scanning (Case 4)
                # Include the handle (with hyphens replaced by spaces) to catch colors from the URL
                text_to_scan = f"{title} {description} {handle.replace('-', ' ')}"
                colors = self._extract_color_from_text(text_to_scan)
                if colors:
                    color_extraction_method = "title_fallback"
                
        # Step 3 & 4: Image Mapping
        color_images = {}
        if len(colors) == 1:
            # Case 1: Single color. All images belong to it.
            color_images[colors[0]] = image_urls
        elif len(colors) > 1:
            # Case 2 & 3: Multiple colors.
            color_images, has_mapped_any = self._map_images_to_colors(images_data, variants, color_opt_pos)
            
            if not has_mapped_any:
                # Case 3: Multiple colors, but no images had variant_ids to map them.
                # Dump to untagged, and flag for review.
                color_images = {"_untagged": image_urls}
                color_needs_review = True
        else:
            # No colors found anywhere.
            color_images = {"_untagged": image_urls}

        # Step 5: Derive color family (handled downstream via _normalize)
        # Step 6: Log method (saved on ScrapedProduct below)
        
        # ---------------------------------------------------------

        product_url = self._build_product_url(f"/products/{handle}")
        in_stock: bool = any(v.get("available", False) for v in variants) if variants else True
        demographic = self._determine_demographic(product_data, category)

        category_tags: list[str] = []
        if category and category.tags:
            category_tags = list(category.tags)
        if product_type_str:
            category_tags.append(product_type_str)
            
        seen: set[str] = set()
        deduped_tags: list[str] = []
        for tag in category_tags:
            tag_lower = tag.lower()
            if tag_lower not in seen:
                seen.add(tag_lower)
                deduped_tags.append(tag)
        category_tags = deduped_tags

        product = self._normalize(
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

        # Attach extended fields
        product.shopify_product_id = shopify_product_id
        product.handle = handle
        product.vendor = vendor
        product.product_type = product_type_str
        product.all_skus = all_skus
        product.color_images = color_images
        product.color_needs_review = color_needs_review
        product.color_extraction_method = color_extraction_method

        return product

    def _extract_sizes(self, product_data: dict[str, Any]) -> tuple[list[str], list[str], int | None]:
        sizes: list[str] = []
        
        config_aliases: dict[str, list[str]] = self.config.option_aliases or {}
        size_aliases: frozenset[str] = _DEFAULT_SIZE_ALIASES | frozenset(
            a.strip().lower() for a in config_aliases.get("size", []) if a.strip()
        )

        options: list[dict[str, Any]] = product_data.get("options", [])
        size_option_position: int | None = None

        if options:
            for opt in options:
                opt_name: str = (opt.get("name") or "").strip().lower()
                if opt_name in size_aliases:
                    sizes = [v for v in opt.get("values", []) if v and v.lower() != "default title"]
                    size_option_position = opt.get("position")
                    break

        # Blind fallback removed to prevent non-size options (like Fabric or Color) from leaking into sizes

        available_size_set: set[str] = set()
        for variant in product_data.get("variants", []):
            if not variant.get("available", False):
                continue
            
            size_val = ""
            if size_option_position == 1:
                size_val = str(variant.get("option1", "") or "").strip()
            elif size_option_position == 2:
                size_val = str(variant.get("option2", "") or "").strip()
            elif size_option_position == 3:
                size_val = str(variant.get("option3", "") or "").strip()
            # Blind fallback removed

            if size_val and size_val.lower() != "default title":
                available_size_set.add(size_val)

        available_sizes = [s for s in sizes if s in available_size_set]
        for s in available_size_set:
            if s not in available_sizes:
                available_sizes.append(s)

        return sizes, available_sizes, size_option_position

    def _extract_colors_from_options(self, product_data: dict[str, Any]) -> tuple[list[str], int | None]:
        colors: list[str] = []
        color_option_position: int | None = None
        
        config_aliases: dict[str, list[str]] = self.config.option_aliases or {}
        color_aliases: frozenset[str] = _DEFAULT_COLOR_ALIASES | frozenset(
            a.strip().lower() for a in config_aliases.get("color", []) if a.strip()
        )

        options: list[dict[str, Any]] = product_data.get("options", [])

        if options:
            for opt in options:
                opt_name: str = (opt.get("name") or "").strip().lower()
                if opt_name in color_aliases:
                    colors = [v for v in opt.get("values", []) if v and v.lower() != "default title"]
                    color_option_position = opt.get("position")
                    break

        return colors, color_option_position

    def _extract_color_from_text(self, text: str) -> list[str]:
        """Case 4: Scan text for known color words as fallback."""
        text_lower = text.lower()
        found_colors = []
        for word in _KNOWN_COLOR_WORDS:
            # Word boundary regex to ensure we don't match "red" inside "shared"
            if re.search(rf"\b{re.escape(word)}\b", text_lower):
                found_colors.append(word.title())
        
        # Deduplicate, keep longest matches if they overlap (e.g. "sky blue" vs "blue")
        # Simplistic approach: just return all unique words found. The normalizer will handle families.
        return list(set(found_colors))

    def _map_images_to_colors(self, images_data: list[dict[str, Any]], variants: list[dict[str, Any]], color_option_position: int | None) -> tuple[dict[str, list[str]], bool]:
        """Map images to colors using variant_ids. Returns (color_images_dict, has_mapped_any_flag)."""
        if color_option_position is None:
            return {}, False

        opt_key = f"option{color_option_position}"
        variant_color_map: dict[int, str] = {}
        
        for variant in variants:
            vid = variant.get("id")
            color_val = str(variant.get(opt_key, "") or "").strip()
            if vid is not None and color_val and color_val.lower() != "default title":
                variant_color_map[int(vid)] = color_val

        if not variant_color_map:
            return {}, False

        color_images: dict[str, list[str]] = {}
        has_mapped_any = False

        for img in images_data:
            src = img.get("src", "")
            if not src:
                continue

            img_variant_ids: list[Any] = img.get("variant_ids") or []
            
            if not img_variant_ids:
                color_images.setdefault("_untagged", []).append(src)
                continue

            img_colors: set[str] = set()
            for vid in img_variant_ids:
                color = variant_color_map.get(int(vid))
                if color:
                    img_colors.add(color)

            if img_colors:
                has_mapped_any = True
                for color in img_colors:
                    color_images.setdefault(color, []).append(src)
            else:
                color_images.setdefault("_untagged", []).append(src)

        return color_images, has_mapped_any

    def _determine_demographic(self, product_data: dict[str, Any], category: CategoryConfig | None) -> str:
        product_type: str = (product_data.get("product_type") or "").lower()
        tags_raw = product_data.get("tags", [])
        if isinstance(tags_raw, str):
            tags_raw = [t.strip() for t in tags_raw.split(",")]
        tags_lower: list[str] = [t.lower() for t in tags_raw]

        searchable: list[str] = [product_type] + tags_lower

        for token in searchable:
            words = set(_TOKEN_SPLIT_RE.split(token))
            words.discard("")
            
            if words & _DEMO_WOMEN:
                return "Women"
            if words & _DEMO_MEN:
                return "Men"
            if words & _DEMO_KIDS:
                return "Kids"

        if category and category.demographic:
            return category.demographic

        # Tiebreaker using demographic_priority
        priority = self.config.demographic_priority
        if priority:
            return priority[0]

        return ""

    @staticmethod
    def _clean_body_html(body_html: str) -> str:
        if not body_html:
            return ""
        soup = BeautifulSoup(body_html, "html.parser")
        return soup.get_text(separator=" ", strip=True)
