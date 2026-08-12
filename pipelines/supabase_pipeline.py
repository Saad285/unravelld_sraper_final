"""
StyleScout Supabase Upload Pipeline
=====================================
Uploads scraped products to Supabase (PostgreSQL) in batches.

Maps ScrapedProduct fields → stylescout_products table columns:
  - brand_id, title, product_url, image_urls
  - current_price, original_price
  - ml_gender, ml_category, ml_color_family, ml_dominant_hex

Uses UPSERT on product_url (the UNIQUE key) so re-runs are idempotent.
Visual/text embeddings are left NULL here — they are filled by the
downstream ML pipeline (run_ml_pipeline.py).
"""

import json
import logging
import os
from typing import Any

from dotenv import load_dotenv

# Load .env from the project root (two levels up from this file)
load_dotenv()

logger = logging.getLogger("stylescout.supabase")


def _get_supabase_client():
    """Create and return a Supabase client from environment variables."""
    from supabase import create_client, Client

    url = os.getenv("SUPABASE_URL")
    key = os.getenv("SUPABASE_KEY")

    if not url or not key:
        raise EnvironmentError(
            "SUPABASE_URL and SUPABASE_KEY must be set in your .env file."
        )

    client: Client = create_client(url, key)
    logger.info("Supabase client created -> %s", url)
    return client


def _product_to_row(product_dict: dict) -> dict[str, Any]:
    """
    Map a ScrapedProduct.to_dict() to a flat row for stylescout_products table.
    """
    attrs = product_dict.get("raw_attributes", {})
    normalized = product_dict.get("normalized", {})

    # --- Gender / demographic ---
    gender_raw = attrs.get("gender", "") or ""
    demographics = normalized.get("demographics", [])
    ml_gender = gender_raw if gender_raw else (demographics[0] if demographics else None)

    # --- Category / apparel type ---
    ml_category = normalized.get("apparel_type") or None

    # --- Color ---
    colors = normalized.get("colors", [])
    # User requested to save the exact extracted color name instead of the generic family bucket
    ml_color_family = colors[0].get("exact") if colors else None
    ml_dominant_hex = colors[0].get("hex_code") if colors else None

    # --- Prices ---
    current_price = float(product_dict.get("raw_current_price") or 0.0)
    original_price = float(product_dict.get("raw_original_price") or 0.0)

    # --- Price to market ratio ---
    price_to_market_ratio = None
    if original_price and original_price > 0 and current_price > 0:
        price_to_market_ratio = round(current_price / original_price, 4)

    # --- Image URLs ---
    image_urls = product_dict.get("image_urls", []) or []

    # --- Sizes ---
    all_sizes       = attrs.get("sizes", []) or []            # every size option
    available_sizes = attrs.get("available_sizes", []) or []  # only in-stock sizes

    # --- Reviews ---
    # The `reviews` column is a Postgres text[] (see schema), so each
    # structured review (author/rating/title/body/date) is serialized to a
    # JSON string per array element — easy to json.loads() back out
    # downstream. Shopify-only for now; other engines leave this empty.
    raw_reviews = product_dict.get("reviews", []) or []
    reviews_serialized = [
        json.dumps(r, ensure_ascii=False, default=str) for r in raw_reviews if r
    ]

    return {
        "brand_id":             product_dict.get("raw_brand_id", "")[:100],
        "title":                (product_dict.get("raw_title", "") or "")[:255],
        "product_url":          product_dict.get("product_url", ""),
        "image_urls":           image_urls,
        "current_price":        current_price,
        "original_price":       original_price,
        "price_to_market_ratio": price_to_market_ratio,
        "is_fake_discount":     False,
        "gender":               ml_gender,
        "category":             ml_category,
        "structure":            None,
        "color_family":         ml_color_family,
        "dominant_hex":         ml_dominant_hex,
        "all_sizes":            all_sizes,
        "available_sizes":      available_sizes,
        "reviews":              reviews_serialized,
    }


def upload_products_to_supabase(
    products: list,
    batch_size: int = 100,
    table: str = "stylescout_products",
) -> dict[str, int]:
    """
    Upload a list of ScrapedProduct objects to Supabase in batches.

    Uses UPSERT on product_url (UNIQUE constraint) so re-runs don't
    create duplicate rows.

    Args:
        products:   List of ScrapedProduct instances.
        batch_size: Number of rows per API call (default 100).
        table:      Target Supabase table name.

    Returns:
        Dict with keys: total, uploaded, skipped, errors
    """
    client = _get_supabase_client()

    stats = {"total": len(products), "uploaded": 0, "skipped": 0, "errors": 0}

    # Convert all products to DB rows up-front, filtering invalid ones
    rows = []
    for p in products:
        try:
            d = p.to_dict() if hasattr(p, "to_dict") else p
            row = _product_to_row(d)

            # Must have a product_url (it's the UNIQUE key)
            if not row.get("product_url"):
                stats["skipped"] += 1
                continue

            rows.append(row)
        except Exception as exc:
            logger.warning("Failed to convert product to DB row: %s", exc)
            stats["errors"] += 1

    logger.info(
        "Prepared %d rows for upload (%d skipped, %d errors)",
        len(rows), stats["skipped"], stats["errors"],
    )

    # Batch upsert into Supabase
    for i in range(0, len(rows), batch_size):
        batch = rows[i : i + batch_size]
        batch_num = (i // batch_size) + 1
        total_batches = (len(rows) + batch_size - 1) // batch_size

        try:
            response = (
                client.table(table)
                .upsert(batch, on_conflict="product_url")
                .execute()
            )

            uploaded_count = len(response.data) if response.data else len(batch)
            stats["uploaded"] += uploaded_count
            logger.info(
                "Batch %d/%d -> OK %d rows upserted",
                batch_num, total_batches, uploaded_count,
            )

        except Exception as exc:
            logger.error(
                "Batch %d/%d -> FAILED: %s",
                batch_num, total_batches, exc,
            )
            stats["errors"] += len(batch)

    logger.info(
        "Supabase upload complete: %d uploaded | %d skipped | %d errors",
        stats["uploaded"], stats["skipped"], stats["errors"],
    )

    # Update brand stats in stylescout_brands table
    if stats["uploaded"] > 0 and rows:
        brand_id = rows[0].get("brand_id", "")
        if brand_id:
            _update_brand_stats(client, brand_id, stats["uploaded"])

    return stats


def _update_brand_stats(client, brand_id: str, product_count: int) -> None:
    """Update total_products and last_scraped_at in stylescout_brands."""
    try:
        client.table("stylescout_brands").upsert({
            "brand_id": brand_id,
            "brand_name": brand_id.replace("_", " ").title(),  # fallback name
            "engine_type": "shopify",
            "base_url": "",
            "total_products": product_count,
            "last_scraped_at": __import__("datetime").datetime.utcnow().isoformat() + "Z",
        }, on_conflict="brand_id").execute()
        logger.info("Brand stats updated: %s -> %d products", brand_id, product_count)
    except Exception as exc:
        logger.warning("Could not update brand stats for %s: %s", brand_id, exc)


def test_supabase_connection() -> bool:
    """
    Quick connectivity test — tries to read rows from stylescout_products.
    Returns True if connection is healthy (even if table is empty).
    """
    try:
        client = _get_supabase_client()
        # Use count to avoid PGRST116 (0 rows = error in single-object mode)
        response = (
            client.table("stylescout_products")
            .select("id, brand_id, title", count="exact")
            .limit(5)
            .execute()
        )
        count = response.count if hasattr(response, "count") and response.count is not None else len(response.data or [])
        logger.info("[OK] Supabase connection OK -- %d row(s) in stylescout_products", count)
        print(f"\n[OK] Supabase connected! Found {count} existing row(s) in stylescout_products.\n")
        if response.data:
            print("Sample rows:")
            for row in response.data:
                print(f"  -> [{row.get('brand_id')}] {row.get('title', '')[:60]}")
        return True
    except Exception as exc:
        err_str = str(exc)
        # PGRST200/PGRST205 = table/relation not found
        if any(code in err_str for code in ("PGRST200", "PGRST205")) or "relation" in err_str.lower() or "does not exist" in err_str.lower() or "schema cache" in err_str.lower():
            print(
                "\n[WARN] Supabase connected but table 'stylescout_products' does NOT exist yet.\n"
                "       Please run the SQL schema setup first (see instructions below).\n"
            )
            logger.warning("Table 'stylescout_products' not found -- run supabase_schema.sql first")
            return False
        logger.error("[FAIL] Supabase connection FAILED: %s", exc)
        print(f"\n[FAIL] Supabase connection FAILED: {exc}\n")
        return False
