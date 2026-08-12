"""Core components: schema, base scraper, exceptions, telemetry, config loader."""

from .schema import ScrapedProduct, ProductAttributes
from .exceptions import (
    BrandScraperException,
    SelectorNotFoundException,
    PaginationExhaustedException,
    RateLimitException,
)
from .telemetry import ScrapeRunReport, track_execution
from .config_loader import (
    BrandConfig,
    CategoryConfig,
    PaginationConfig,
    SelectorsConfig,
    PlaywrightOptions,
    load_brand_config,
    load_all_brands,
)
from .base_scraper import BaseBrandScraper

__all__ = [
    "ScrapedProduct", "ProductAttributes",
    "BrandScraperException", "SelectorNotFoundException",
    "PaginationExhaustedException", "RateLimitException",
    "ScrapeRunReport", "track_execution",
    "BrandConfig", "CategoryConfig", "PaginationConfig",
    "SelectorsConfig", "PlaywrightOptions",
    "load_brand_config", "load_all_brands",
    "BaseBrandScraper",
]
