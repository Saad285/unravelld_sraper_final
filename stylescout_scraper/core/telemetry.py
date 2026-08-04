"""Telemetry: run reports and the ``track_execution`` async decorator."""

from __future__ import annotations

import functools
import logging
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from typing import Any, Callable, TYPE_CHECKING

if TYPE_CHECKING:
    from .schema import ScrapedProduct  # pragma: no cover

logger = logging.getLogger("stylescout.telemetry")


@dataclass
class ScrapeRunReport:
    """Immutable record produced after every scrape run.

    Attributes:
        brand_id: Brand slug that was scraped.
        engine_type: Engine class used (``shopify``, ``static``, ``playwright``).
        started_at: ISO-8601 UTC start timestamp.
        finished_at: ISO-8601 UTC finish timestamp.
        duration_seconds: Wall-clock seconds elapsed.
        total_records: Number of :class:`ScrapedProduct` objects returned.
        success: Whether the run completed without exceptions.
        error_message: Stringified exception if ``success`` is False, else None.
        data_loss_flag: True when the result set is suspiciously small.
    """

    brand_id: str = ""
    engine_type: str = ""
    started_at: str = ""
    finished_at: str = ""
    duration_seconds: float = 0.0
    total_records: int = 0
    success: bool = True
    error_message: str | None = None
    data_loss_flag: bool = False

    def to_dict(self) -> dict[str, Any]:
        """Serialize the report to a plain dictionary."""
        return asdict(self)


def track_execution(
    brand_id: str, engine_type: str
) -> Callable:
    """Async decorator factory that wraps a scrape coroutine with telemetry.

    Usage::

        @track_execution(brand_id="sapphire", engine_type="shopify")
        async def scrape(self) -> list[ScrapedProduct]:
            ...

    The decorated function will return a **tuple**
    ``(list[ScrapedProduct], ScrapeRunReport)`` instead of a bare list.
    On exception the products list is empty and the report captures the error.

    Args:
        brand_id: Brand slug for the report.
        engine_type: Engine class label for the report.

    Returns:
        A decorator that wraps an ``async def`` returning
        ``list[ScrapedProduct]``.
    """

    def decorator(fn: Callable) -> Callable:
        @functools.wraps(fn)
        async def wrapper(*args: Any, **kwargs: Any) -> tuple:
            from .schema import ScrapedProduct  # local import to avoid circular

            started_at = datetime.now(timezone.utc)
            logger.info(
                "Scrape started — brand=%s engine=%s", brand_id, engine_type
            )

            products: list[ScrapedProduct] = []
            success = True
            error_message: str | None = None

            try:
                products = await fn(*args, **kwargs)
            except Exception as exc:
                success = False
                error_message = str(exc)
                logger.exception(
                    "Scrape failed — brand=%s engine=%s error=%s",
                    brand_id,
                    engine_type,
                    error_message,
                )

            finished_at = datetime.now(timezone.utc)
            duration = (finished_at - started_at).total_seconds()

            report = ScrapeRunReport(
                brand_id=brand_id,
                engine_type=engine_type,
                started_at=started_at.isoformat(),
                finished_at=finished_at.isoformat(),
                duration_seconds=round(duration, 3),
                total_records=len(products),
                success=success,
                error_message=error_message,
                data_loss_flag=False,
            )

            logger.info(
                "Scrape finished — brand=%s engine=%s duration=%.3fs records=%d success=%s",
                brand_id,
                engine_type,
                duration,
                len(products),
                success,
            )

            return products, report

        return wrapper

    return decorator
