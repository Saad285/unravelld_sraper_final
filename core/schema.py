"""Normalized output schema for scraped product data."""

from dataclasses import dataclass, asdict, field
from datetime import datetime, timezone
from typing import Optional
import re


def safe_float(value: object, default: float = 0.0) -> float:
    """Parse a price value into a float, handling commas, currency symbols, and None.

    Args:
        value: The raw price value (str, int, float, or None).
        default: Fallback value if parsing fails.

    Returns:
        Parsed float or the default.
    """
    if value is None:
        return default
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        # Strip common currency symbols and whitespace
        cleaned = re.sub(r'[^\d.,\-]', '', value.strip())
        # Remove commas used as thousands separators
        cleaned = cleaned.replace(',', '')
        if not cleaned:
            return default
        try:
            return float(cleaned)
        except ValueError:
            return default
    return default


@dataclass
class ProductAttributes:
    """Nested attribute bag carried by every ScrapedProduct."""

    sizes: list[str] = field(default_factory=list)          # all sizes on product
    available_sizes: list[str] = field(default_factory=list) # sizes currently in stock
    colors: list[str] = field(default_factory=list)
    category_tags: list[str] = field(default_factory=list)
    gender: str = ""


@dataclass
class NormalizedColor:
    exact: str
    family: str
    hex_code: str


@dataclass
class NormalizedAttributes:
    """Advanced FYP-level normalized fields for downstream ML/AI modules."""
    
    colors: list[NormalizedColor] = field(default_factory=list)
    sizes: list[str] = field(default_factory=list)
    demographics: list[str] = field(default_factory=list)
    fabric_types: list[str] = field(default_factory=list)
    piece_count: int = 1
    apparel_type: str = ""
    vton_category: str = ""  # Top, Bottom, Full Body (for Virtual Try-On)
    occasions: list[str] = field(default_factory=list)
    pattern_type: list[str] = field(default_factory=list)
    
    # ML / DL Extracted Fields
    ml_season: str = ""
    nlp_craftsmanship: list[str] = field(default_factory=list)
    price_tier: str = ""
    is_high_value_steal: bool = False


@dataclass
class ScrapedProduct:
    """Canonical, brand-agnostic product record emitted by every engine.

    Attributes:
        raw_brand_id: Slug identifier for the brand (e.g. ``sapphire``).
        raw_title: Product title as scraped from the page.
        raw_current_price: Active selling price after any discount.
        raw_original_price: Original / crossed-out price (0.0 if absent).
        raw_sku: Stock-keeping unit string when available.
        product_url: Fully-qualified URL to the product detail page.
        image_urls: List of product image URLs.
        description: Plain text product description or styling info.
        in_stock: Boolean flag indicating if the product is available to purchase.
        raw_attributes: Structured attribute bag (sizes, colors, etc.).
        scraped_at: ISO-8601 UTC timestamp of when the scrape occurred.
    """

    raw_brand_id: str = ""
    raw_title: str = ""
    raw_current_price: float = 0.0
    raw_original_price: float = 0.0
    raw_sku: str = ""

    # --- Stable Shopify identity fields (Point 6) ---
    # These never change for a given product on a given store and should be
    # used as the primary key when deciding new-vs-update during DB upserts.
    shopify_product_id: str = ""          # Shopify numeric product ID (stable)
    handle: str = ""                       # URL handle (stable, human-readable)
    vendor: str = ""                       # Vendor string from Shopify metadata
    product_type: str = ""                 # Shopify product_type classification
    all_skus: list[str] = field(default_factory=list)  # All variant SKUs, deduplicated

    product_url: str = ""
    image_urls: list[str] = field(default_factory=list)

    # --- Color → image mapping (Point 2) ---
    # Maps each color name to the list of image URLs tagged to that color by
    # Shopify's variant_ids mechanism. Images not tagged to any variant are
    # stored under the special key "_untagged" (lifestyle shots / fallback).
    color_images: dict[str, list[str]] = field(default_factory=dict)
    
    # --- Color extraction metadata (Cases 3 & 4) ---
    color_needs_review: bool = False
    color_extraction_method: str = ""

    # --- Reviews (Shopify engine only — see core/review_extractor.py) ---
    # Each entry: {author, rating, title, body, date, verified}. Populated
    # best-effort from whatever review app (Judge.me, Loox, Stamped, Yotpo,
    # Shopify's native app, etc.) the storefront happens to use; empty list
    # if none was detected. Does not affect color/variant parsing.
    reviews: list[dict] = field(default_factory=list)
    review_count: int = 0
    average_rating: float = 0.0
    review_extraction_method: str = ""

    description: str = ""
    size_chart_html: str = ""
    in_stock: bool = True
    raw_attributes: ProductAttributes = field(default_factory=ProductAttributes)
    normalized: NormalizedAttributes = field(default_factory=NormalizedAttributes)
    scraped_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    # ------------------------------------------------------------------
    # Public helpers
    # ------------------------------------------------------------------

    def to_dict(self) -> dict:
        """Serialize the product to a plain dictionary."""
        return asdict(self)

    def validate(self) -> bool:
        """Return True when the minimum required fields are populated.

        A product is considered valid if *raw_brand_id*, *raw_title*,
        and *product_url* are all non-empty strings.
        """
        return bool(self.raw_brand_id and self.raw_title and self.product_url)
