"""Scraping engines: Shopify (Class A), Static (Class B), Playwright (Class C)."""

from .shopify_engine import ShopifyEngine
from .static_engine import StaticEngine
from .playwright_engine import PlaywrightEngine

ENGINE_MAP: dict[str, type] = {
    "shopify": ShopifyEngine,
    "static": StaticEngine,
    "playwright": PlaywrightEngine,
}

__all__ = ["ShopifyEngine", "StaticEngine", "PlaywrightEngine", "ENGINE_MAP"]
