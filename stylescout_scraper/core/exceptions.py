"""Custom exception hierarchy for brand scrapers."""

from datetime import datetime, timezone


class BrandScraperException(Exception):
    """Base exception for all scraper errors.

    Attributes:
        brand_id: Slug of the brand that triggered the error.
        message: Human-readable description.
        timestamp: ISO-8601 UTC string recorded when the exception was created.
    """

    def __init__(self, brand_id: str = "unknown", message: str = "Unknown error") -> None:
        self.brand_id: str = brand_id
        self.message: str = message
        self.timestamp: str = datetime.now(timezone.utc).isoformat()
        super().__init__(f"[{self.brand_id}] {self.message}")


class SelectorNotFoundException(BrandScraperException):
    """Raised when a required CSS/XPath selector returns no matches.

    Attributes:
        selector: The CSS or XPath expression that failed.
        url: The page URL being scraped at the time.
    """

    def __init__(self, brand_id: str = "unknown", selector: str = "unknown_selector", url: str = "unknown_url") -> None:
        self.selector: str = selector
        self.url: str = url
        message = f"Selector '{selector}' returned no results on {url}"
        super().__init__(brand_id, message)


class PaginationExhaustedException(BrandScraperException):
    """Raised when the scraper hits the configured max_pages limit
    without encountering a natural pagination end signal."""

    def __init__(self, brand_id: str = "unknown", max_pages: int = 0) -> None:
        message = f"Pagination exhausted after {max_pages} pages without natural end"
        super().__init__(brand_id, message)


class RateLimitException(BrandScraperException):
    """Raised when the target server returns a rate-limit response (HTTP 429, etc.).

    Attributes:
        status_code: HTTP status code received.
        retry_after: Seconds to wait before retrying (None if header absent).
    """

    def __init__(
        self,
        brand_id: str,
        status_code: int,
        retry_after: float | None = None,
    ) -> None:
        self.status_code: int = status_code
        self.retry_after: float | None = retry_after
        retry_hint = f", retry after {retry_after}s" if retry_after else ""
        message = f"Rate-limited with HTTP {status_code}{retry_hint}"
        super().__init__(brand_id, message)
