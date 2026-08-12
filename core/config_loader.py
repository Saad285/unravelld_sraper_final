"""Configuration loader — reads per-brand JSON configs into typed dataclasses."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

logger = logging.getLogger("stylescout.config")


# ------------------------------------------------------------------ #
# Dataclass definitions
# ------------------------------------------------------------------ #

@dataclass
class CategoryConfig:
    """Single scraping category (e.g. ``unstitched-women``)."""

    url: str = ""
    url_suffix: str = ""
    demographic: str = ""
    tags: list[str] = field(default_factory=list)


@dataclass
class PaginationConfig:
    """Pagination limits for the brand."""

    max_pages: int = 20
    page_size: int = 250


@dataclass
class SelectorsConfig:
    """CSS / XPath selectors used by Static and Playwright engines."""

    product_card: str = ""
    title: str = ""
    price: str = ""
    original_price: str = ""
    image: str = ""
    link: str = ""
    description: str = ""
    size_chart: str = ""
    in_stock: str = ""
    next_page: str = ""


@dataclass
class PlaywrightOptions:
    """Extra options specific to the Playwright (Class C) engine."""

    scroll_count: int = 6
    scroll_delay_ms: int = 800
    wait_for_selector: str = ""
    intercept_patterns: list[str] = field(default_factory=list)


@dataclass
class BrandConfig:
    """Top-level, fully-resolved configuration for a single brand.

    Attributes:
        brand_id: URL-safe slug (e.g. ``sapphire``).
        brand_name: Human-readable name (e.g. ``Sapphire``).
        engine_type: One of ``shopify``, ``static``, ``playwright``.
        base_url: Root domain including scheme (``https://www.sapphireonline.pk``).
        enabled: If False the brand is skipped during bulk runs.
        rate_limit_seconds: Minimum delay between consecutive requests.
        categories: List of category URLs / metadata to crawl.
        pagination: Pagination settings.
        selectors: CSS / XPath selectors for product extraction.
        playwright_options: Playwright-specific tuning knobs.
        extra: Arbitrary key-value pairs for brand-specific overrides.
    """

    brand_id: str = ""
    brand_name: str = ""
    engine_type: str = ""  # 'shopify' | 'static' | 'playwright'
    base_url: str = ""
    enabled: bool = True
    rate_limit_seconds: float = 1.0
    currency: str = "PKR"
    categories: list[CategoryConfig] = field(default_factory=list)
    pagination: PaginationConfig = field(default_factory=PaginationConfig)
    selectors: SelectorsConfig = field(default_factory=SelectorsConfig)
    playwright_options: PlaywrightOptions = field(default_factory=PlaywrightOptions)
    extra: dict[str, Any] = field(default_factory=dict)

    # --- Shopify engine extended config (read from brand JSON) ---
    # option_aliases: per-brand synonyms for color/size option names (Point 1).
    # e.g. {"color": ["shade", "rang"], "size": ["saiz"]}
    option_aliases: dict[str, list[str]] = field(default_factory=dict)
    # exclude_url_suffixes: collection URL suffixes to never scrape (Point 5).
    exclude_url_suffixes: list[str] = field(default_factory=list)
    # demographic_priority: ordered demographic preference for this brand (used
    # by the demographic inference logic as a tiebreaker).
    demographic_priority: list[str] = field(default_factory=list)


# ------------------------------------------------------------------ #
# Helper: dict → nested dataclass
# ------------------------------------------------------------------ #

def _build_categories(raw: list[dict[str, Any]]) -> list[CategoryConfig]:
    """Convert a list of raw dicts into ``CategoryConfig`` instances."""
    return [CategoryConfig(**{k: v for k, v in cat.items() if k in CategoryConfig.__dataclass_fields__}) for cat in raw]


def _build_selectors(raw: dict[str, Any]) -> SelectorsConfig:
    filtered = {k: v for k, v in raw.items() if k in SelectorsConfig.__dataclass_fields__}
    return SelectorsConfig(**filtered)


def _build_pagination(raw: dict[str, Any]) -> PaginationConfig:
    filtered = {k: v for k, v in raw.items() if k in PaginationConfig.__dataclass_fields__}
    return PaginationConfig(**filtered)


def _build_playwright(raw: dict[str, Any]) -> PlaywrightOptions:
    filtered = {k: v for k, v in raw.items() if k in PlaywrightOptions.__dataclass_fields__}
    return PlaywrightOptions(**filtered)


# ------------------------------------------------------------------ #
# Public API
# ------------------------------------------------------------------ #

_REQUIRED_FIELDS = {"brand_id", "brand_name", "engine_type", "base_url"}
_VALID_ENGINES = {"shopify", "static", "playwright"}


def load_brand_config(path: Path) -> BrandConfig:
    """Load and validate a single brand configuration from a JSON file.

    Args:
        path: Path to the ``.json`` config file.

    Returns:
        A fully-constructed :class:`BrandConfig` instance.

    Raises:
        ValueError: If required fields are missing or engine_type is invalid.
        FileNotFoundError: If *path* does not exist.
        json.JSONDecodeError: If the file is not valid JSON.
    """
    path = Path(path)
    with path.open("r", encoding="utf-8") as fh:
        data: dict[str, Any] = json.load(fh)

    # ------ validate required fields ------
    missing = _REQUIRED_FIELDS - set(data.keys())
    if missing:
        raise ValueError(
            f"Config {path.name} is missing required field(s): {', '.join(sorted(missing))}"
        )

    engine = data.get("engine_type", "")
    if engine not in _VALID_ENGINES:
        raise ValueError(
            f"Config {path.name} has invalid engine_type '{engine}'. "
            f"Must be one of {_VALID_ENGINES}"
        )

    # ------ build nested dataclasses ------
    categories = _build_categories(data.pop("categories", []))
    
    # Auto-resolve URLs from suffixes if url is empty
    base_url = data.get("base_url", "").rstrip("/")
    for cat in categories:
        if not cat.url and cat.url_suffix:
            # Ensure the suffix starts with a slash
            suffix = cat.url_suffix if cat.url_suffix.startswith("/") else f"/{cat.url_suffix}"
            cat.url = f"{base_url}{suffix}"
            
    pagination = _build_pagination(data.pop("pagination", {}))
    selectors = _build_selectors(data.pop("selectors", {}))
    playwright_options = _build_playwright(data.pop("playwright_options", {}))
    extra = data.pop("extra", {})

    # Remove known top-level keys handled above so we don't pass them twice
    top_keys = {f for f in BrandConfig.__dataclass_fields__ if f not in (
        "categories", "pagination", "selectors", "playwright_options", "extra"
    )}
    top_level = {k: v for k, v in data.items() if k in top_keys}

    return BrandConfig(
        **top_level,
        categories=categories,
        pagination=pagination,
        selectors=selectors,
        playwright_options=playwright_options,
        extra=extra,
    )


def load_all_brands(directory: Path) -> list[BrandConfig]:
    """Load every enabled brand config from a directory of JSON files.

    Files whose names start with ``_`` (e.g. ``_template.json``) are
    silently skipped.  Invalid configs emit a warning and are excluded
    from the result list — they do **not** crash the loader.

    Args:
        directory: Path to the directory containing ``.json`` brand configs.

    Returns:
        A list of :class:`BrandConfig` objects sorted by ``brand_id``,
        filtered to ``enabled=True``.
    """
    directory = Path(directory)
    configs: list[BrandConfig] = []

    for json_path in sorted(directory.glob("*.json")):
        if json_path.name.startswith("_"):
            logger.debug("Skipping template file: %s", json_path.name)
            continue

        try:
            cfg = load_brand_config(json_path)
        except (ValueError, json.JSONDecodeError, FileNotFoundError) as exc:
            logger.warning("Skipping invalid config %s: %s", json_path.name, exc)
            continue

        if not cfg.enabled:
            logger.info("Brand '%s' is disabled — skipping.", cfg.brand_id)
            continue

        configs.append(cfg)

    logger.info("Loaded %d enabled brand config(s) from %s", len(configs), directory)
    return sorted(configs, key=lambda c: c.brand_id)
