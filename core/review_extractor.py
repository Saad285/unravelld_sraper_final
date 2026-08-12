"""
Review Extraction — provider-agnostic scraper for Shopify product reviews
============================================================================
Reviews live inside third-party apps (Judge.me, Loox, Stamped.io, Yotpo,
Okendo, or Shopify's own free "Product reviews" app) rather than in the
``/products.json`` feed, so there is no single API every brand shares. This
module fetches the rendered product page once and tries, in priority order,
the extraction strategies that cover the large majority of Shopify review
apps in practice:

  1. schema.org JSON-LD (``<script type="application/ld+json">`` with a
     ``Product`` node carrying ``review`` / ``aggregateRating``). Nearly
     every review app emits this for Google star-rating rich snippets, so
     it is the most reliable, provider-agnostic signal and is tried first.
  2. schema.org microdata (``itemprop="review"`` / ``reviewBody`` /
     ``ratingValue``) — the non-JSON-LD equivalent of the above.
  3. Named-selector fallbacks for the review apps most commonly installed
     on Shopify fashion storefronts: Judge.me, Shopify's native app, Loox,
     Stamped.io, and Yotpo.

This module is intentionally isolated from color/variant parsing — it knows
nothing about ``ShopifyEngine``'s color pipeline and never touches it. It
also never raises: an unrecognized or review-less page simply yields an
empty result, which the caller can log and move past.
"""

from __future__ import annotations

import json
import re
from typing import Any

from bs4 import BeautifulSoup

_RATING_RE = re.compile(r"(\d(?:\.\d)?)\s*(?:out of|/)\s*5", re.IGNORECASE)

_EMPTY_RESULT: dict[str, Any] = {
    "reviews": [],
    "review_count": 0,
    "average_rating": 0.0,
    "method": "",
}


def _empty_result() -> dict[str, Any]:
    return {"reviews": [], "review_count": 0, "average_rating": 0.0, "method": ""}


def _clean(text: str | None) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip()


def extract_reviews_from_html(html: str, max_reviews: int = 20) -> dict[str, Any]:
    """Parse a fully-rendered product page HTML string for customer reviews.

    Args:
        html: Raw HTML of a product detail page.
        max_reviews: Cap on the number of individual reviews returned.

    Returns:
        Dict with keys: ``reviews`` (list[dict]), ``review_count`` (int),
        ``average_rating`` (float), ``method`` (str — which strategy hit,
        or ``""`` if nothing was found).
    """
    if not html:
        return _empty_result()

    try:
        soup = BeautifulSoup(html, "html.parser")
    except Exception:  # noqa: BLE001 - malformed HTML must never crash the run
        return _empty_result()

    result = _from_json_ld(soup, max_reviews)
    if result["reviews"] or result["review_count"]:
        return result

    result = _from_microdata(soup, max_reviews)
    if result["reviews"]:
        return result

    return _from_named_selectors(soup, max_reviews)


# ---------------------------------------------------------------------------
# Strategy 1: schema.org JSON-LD
# ---------------------------------------------------------------------------

def _from_json_ld(soup: BeautifulSoup, max_reviews: int) -> dict[str, Any]:
    reviews: list[dict[str, Any]] = []
    review_count = 0
    average_rating = 0.0

    for tag in soup.find_all("script", attrs={"type": "application/ld+json"}):
        try:
            raw_text = tag.string if tag.string is not None else tag.get_text()
            data = json.loads(raw_text or "")
        except (ValueError, TypeError):
            continue

        nodes: list[Any] = data if isinstance(data, list) else [data]
        idx = 0
        while idx < len(nodes):
            node = nodes[idx]
            idx += 1
            if not isinstance(node, dict):
                continue
            graph = node.get("@graph")
            if isinstance(graph, list):
                nodes.extend(graph)

            node_type = node.get("@type", "")
            is_product = "Product" in node_type if isinstance(node_type, list) else node_type == "Product"
            if not is_product:
                continue

            agg = node.get("aggregateRating")
            if isinstance(agg, dict):
                try:
                    average_rating = float(agg.get("ratingValue") or 0) or average_rating
                except (TypeError, ValueError):
                    pass
                try:
                    review_count = int(agg.get("reviewCount") or agg.get("ratingCount") or 0) or review_count
                except (TypeError, ValueError):
                    pass

            raw_reviews = node.get("review")
            if not raw_reviews:
                continue
            raw_reviews = raw_reviews if isinstance(raw_reviews, list) else [raw_reviews]
            for rv in raw_reviews[: max_reviews - len(reviews)]:
                if not isinstance(rv, dict) or len(reviews) >= max_reviews:
                    continue
                author = rv.get("author")
                if isinstance(author, dict):
                    author = author.get("name", "")

                rating_val = None
                rr = rv.get("reviewRating")
                if isinstance(rr, dict):
                    try:
                        rating_val = float(rr.get("ratingValue"))
                    except (TypeError, ValueError):
                        rating_val = None

                reviews.append({
                    "author": _clean(author) if isinstance(author, str) else "",
                    "rating": rating_val,
                    "title": _clean(rv.get("name")),
                    "body": _clean(rv.get("reviewBody")),
                    "date": _clean(rv.get("datePublished")),
                    "verified": None,
                })

    if reviews or review_count:
        return {
            "reviews": reviews,
            "review_count": review_count or len(reviews),
            "average_rating": average_rating,
            "method": "json_ld",
        }
    return _empty_result()


# ---------------------------------------------------------------------------
# Strategy 2: schema.org microdata
# ---------------------------------------------------------------------------

def _from_microdata(soup: BeautifulSoup, max_reviews: int) -> dict[str, Any]:
    reviews: list[dict[str, Any]] = []

    for node in soup.select('[itemprop="review"]')[:max_reviews]:
        author = node.select_one('[itemprop="author"]')
        body = node.select_one('[itemprop="reviewBody"]')
        rating = node.select_one('[itemprop="ratingValue"]')
        title = node.select_one('[itemprop="name"]')
        date = node.select_one('[itemprop="datePublished"]')

        rating_val = None
        if rating is not None:
            raw = rating.get("content") or rating.get_text()
            try:
                rating_val = float(raw)
            except (TypeError, ValueError):
                rating_val = None

        body_text = _clean(body.get_text()) if body is not None else ""
        if not body_text:
            continue

        reviews.append({
            "author": _clean(author.get_text()) if author is not None else "",
            "rating": rating_val,
            "title": _clean(title.get_text()) if title is not None else "",
            "body": body_text,
            "date": (date.get("content") if date is not None else "") or "",
            "verified": None,
        })

    if not reviews:
        return _empty_result()

    return {
        "reviews": reviews,
        "review_count": len(reviews),
        "average_rating": 0.0,
        "method": "microdata",
    }


# ---------------------------------------------------------------------------
# Strategy 3: named-selector fallbacks for the top Shopify review apps
# ---------------------------------------------------------------------------

_PROVIDER_SELECTORS: list[dict[str, str]] = [
    {  # Judge.me
        "name": "judgeme",
        "container": ".jdgm-rev",
        "author": ".jdgm-rev__author",
        "title": ".jdgm-rev__title",
        "body": ".jdgm-rev__body",
        "date": ".jdgm-rev__timestamp",
        "rating_on": ".jdgm-rev__rating",
        "rating_attr": "data-score",
    },
    {  # Shopify's own free "Product reviews" app
        "name": "shopify_native",
        "container": ".spr-review",
        "author": ".spr-review-header-byline",
        "title": ".spr-review-header-title",
        "body": ".spr-review-content-body",
        "date": ".spr-review-header-byline",
        "rating_on": ".spr-review-header-starratings",
        "rating_attr": "data-rating",
    },
    {  # Loox
        "name": "loox",
        "container": ".loox-review",
        "author": ".loox-review-user-name",
        "title": "",
        "body": ".loox-review-content",
        "date": ".loox-review-date",
        "rating_on": ".loox-rating",
        "rating_attr": "data-rating",
    },
    {  # Stamped.io
        "name": "stamped",
        "container": ".stamped-review",
        "author": ".stamped-review-author",
        "title": ".stamped-review-title",
        "body": ".stamped-review-content, .stamped-review-body",
        "date": ".stamped-review-date",
        "rating_on": ".stamped-fa-star",
        "rating_attr": "data-rating",
    },
    {  # Yotpo
        "name": "yotpo",
        "container": ".yotpo-review",
        "author": ".yotpo-user-name",
        "title": ".yotpo-review-title",
        "body": ".content-review",
        "date": ".yotpo-review-date",
        "rating_on": ".yotpo-review-stars",
        "rating_attr": "data-rating",
    },
]


def _extract_rating(node, rating_attr: str) -> float | None:
    if node is None:
        return None
    raw = node.get(rating_attr) or node.get_text()
    if not raw:
        return None
    try:
        return float(raw)
    except (TypeError, ValueError):
        pass
    match = _RATING_RE.search(str(raw))
    if match:
        try:
            return float(match.group(1))
        except (TypeError, ValueError):
            return None
    return None


def _from_named_selectors(soup: BeautifulSoup, max_reviews: int) -> dict[str, Any]:
    for provider in _PROVIDER_SELECTORS:
        containers = soup.select(provider["container"])
        if not containers:
            continue

        reviews: list[dict[str, Any]] = []
        for node in containers[:max_reviews]:
            body_node = node.select_one(provider["body"]) if provider["body"] else None
            body_text = _clean(body_node.get_text()) if body_node is not None else ""
            if not body_text:
                continue

            author_node = node.select_one(provider["author"]) if provider["author"] else None
            title_node = node.select_one(provider["title"]) if provider["title"] else None
            date_node = node.select_one(provider["date"]) if provider["date"] else None
            rating_node = node.select_one(provider["rating_on"]) if provider["rating_on"] else None

            reviews.append({
                "author": _clean(author_node.get_text()) if author_node is not None else "",
                "rating": _extract_rating(rating_node, provider["rating_attr"]),
                "title": _clean(title_node.get_text()) if title_node is not None else "",
                "body": body_text,
                "date": _clean(date_node.get_text()) if date_node is not None else "",
                "verified": None,
            })

        if reviews:
            return {
                "reviews": reviews,
                "review_count": len(reviews),
                "average_rating": 0.0,
                "method": provider["name"],
            }

    return _empty_result()
