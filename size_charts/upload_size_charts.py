"""
StyleScout — Size Chart Uploader + Product Linker
===================================================
Two operations in one script:

  python upload_size_charts.py upload
      → Reads size_charts_data.json and upserts all rows into brand_size_charts table

  python upload_size_charts.py link
      → Scans stylescout_products and assigns size_chart_key to each product
        based on brand_id + garment type matching

  python upload_size_charts.py both
      → Runs upload then link in sequence

Usage:
    cd d:\\FYP\\StyleScout_latest\\unravelld_sraper_final
    python size_charts/upload_size_charts.py upload
    python size_charts/upload_size_charts.py link
"""

import os
import sys
import json
import re
from pathlib import Path

import requests

# ---------------------------------------------------------------------------
# Load .env from project root
# ---------------------------------------------------------------------------
_env_path = Path(__file__).parent.parent / ".env"
if _env_path.exists():
    with open(_env_path) as _f:
        for _line in _f:
            _line = _line.strip()
            if _line and not _line.startswith("#") and "=" in _line:
                _k, _v = _line.split("=", 1)
                os.environ.setdefault(_k.strip(), _v.strip())

SUPABASE_URL = os.environ.get("SUPABASE_URL", "").rstrip("/")
SUPABASE_KEY = os.environ.get("SUPABASE_KEY") or os.environ.get("SUPABASE_SERVICE_KEY", "")

if not SUPABASE_URL or not SUPABASE_KEY:
    print("ERROR: SUPABASE_URL / SUPABASE_KEY not found in .env")
    sys.exit(1)

HEADERS = {
    "apikey":        SUPABASE_KEY,
    "Authorization": f"Bearer {SUPABASE_KEY}",
    "Content-Type":  "application/json",
    "Prefer":        "resolution=merge-duplicates",   # upsert on conflict
}

DATA_FILE = Path(__file__).parent / "size_charts_data.json"


# ---------------------------------------------------------------------------
# Garment-type keyword normalizer
# Maps any raw garment type / ml_category value → a canonical type string
# that matches the keys used in size_charts_data.json
# ---------------------------------------------------------------------------
_GARMENT_TYPE_MAP = {
    # Tops / shirts
    "shirt": "shirt", "shirts": "shirt", "top": "shirt", "tops": "shirt",
    "t-shirt": "shirt", "tshirt": "shirt", "polo": "shirt",
    "hoodie": "shirt", "sweatshirt": "shirt", "jacket": "shirt",
    "blouse": "shirt", "waistcoat": "shirt",

    # Kurta / kameez
    "kurta": "kurta", "kurtas": "kurta", "kameez": "kurta",
    "kurti": "kurta", "kurtis": "kurta", "tunic": "kurta",
    "shalwar kameez": "kurta", "3 piece": "kurta", "2 piece": "kurta",
    "unstitched": "kurta", "lawn": "kurta",

    # Trousers / formal bottoms
    "trouser": "trouser", "trousers": "trouser",
    "pant": "trouser", "pants": "trouser", "chino": "trouser",

    # Jeans / denim
    "jeans": "jeans", "jean": "jeans", "denim": "jeans",
    "baggy jeans": "jeans", "slim fit jeans": "jeans", "straight jeans": "jeans",

    # Dresses
    "dress": "dress", "dresses": "dress", "gown": "dress",
    "jumpsuit": "dress", "romper": "dress",

    # ML pipeline canonical values
    "top": "shirt", "bottom": "trouser", "full suit": "kurta",
}


def normalize_garment_type(raw: str) -> str | None:
    """
    Convert a raw category/garment string to the canonical garment_type
    key used in size_charts_data.json. Returns None if not matched.
    """
    if not raw:
        return None
    cleaned = re.sub(r"[^a-z0-9 ]", " ", str(raw).lower()).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)

    # Exact match first
    if cleaned in _GARMENT_TYPE_MAP:
        return _GARMENT_TYPE_MAP[cleaned]

    # Keyword substring fallback
    for kw, canonical in _GARMENT_TYPE_MAP.items():
        if kw in cleaned:
            return canonical

    return None


# ---------------------------------------------------------------------------
# Operation 1: Upload size charts from JSON → Supabase
# ---------------------------------------------------------------------------
def upload_size_charts():
    print(f"\n{'='*60}")
    print("  UPLOAD: size_charts_data.json → Supabase brand_size_charts")
    print(f"{'='*60}\n")

    with open(DATA_FILE, encoding="utf-8") as f:
        data = json.load(f)

    # Remove the instructions block if present
    data.pop("_instructions", None)

    rows_to_upsert = []
    for brand_id, garment_types in data.items():
        for garment_type, chart in garment_types.items():
            unit  = chart.get("unit", "cm")
            notes = chart.get("notes")
            sizes = chart.get("sizes", [])

            for size in sizes:
                rows_to_upsert.append({
                    "brand_id":     brand_id,
                    "garment_type": garment_type,
                    "size_label":   size["label"],
                    "sort_order":   size.get("sort_order", 0),
                    "measurements": size["measurements"],
                    "unit":         unit,
                    "notes":        notes,
                })

    print(f"  Prepared {len(rows_to_upsert)} size chart rows across "
          f"{len(data)} brands.\n")

    # Upsert in chunks of 500
    CHUNK = 500
    url = f"{SUPABASE_URL}/rest/v1/brand_size_charts"
    inserted = 0
    for i in range(0, len(rows_to_upsert), CHUNK):
        chunk = rows_to_upsert[i: i + CHUNK]
        resp = requests.post(url, headers=HEADERS, json=chunk, timeout=30)
        if resp.status_code not in (200, 201):
            print(f"  [ERROR] Chunk {i//CHUNK + 1}: {resp.status_code} — {resp.text[:300]}")
        else:
            inserted += len(chunk)
            print(f"  Upserted {inserted}/{len(rows_to_upsert)} rows...")

    print(f"\n  ✅ Done. {inserted} rows upserted into brand_size_charts.")


# ---------------------------------------------------------------------------
# Operation 2: Link products to their size chart key
# ---------------------------------------------------------------------------
def link_products_to_charts():
    print(f"\n{'='*60}")
    print("  LINK: Assigning size_chart_key to stylescout_products")
    print(f"{'='*60}\n")

    # Load the chart data to know which (brand, garment_type) combos exist
    with open(DATA_FILE, encoding="utf-8") as f:
        chart_data = json.load(f)
    chart_data.pop("_instructions", None)

    # Build a set of valid (brand_id, garment_type) combos from the JSON
    available_charts: set[tuple] = set()
    for brand_id, garment_types in chart_data.items():
        for garment_type in garment_types:
            available_charts.add((brand_id, garment_type))

    # Fetch all products (page through)
    print("  Fetching products from Supabase...")
    products_url = f"{SUPABASE_URL}/rest/v1/stylescout_products"
    all_products = []
    offset, page_size = 0, 1000
    fetch_headers = {**HEADERS, "Prefer": "return=representation"}

    while True:
        params = {
            "select": "id,brand_id,ml_category",
            "limit":  str(page_size),
            "offset": str(offset),
        }
        resp = requests.get(products_url, headers=fetch_headers, params=params, timeout=30)
        resp.raise_for_status()
        page = resp.json()
        if not page:
            break
        all_products.extend(page)
        print(f"  Fetched {len(all_products)} products...")
        if len(page) < page_size:
            break
        offset += page_size

    print(f"\n  Total products: {len(all_products)}")

    # Match each product to a size chart key
    matched = 0
    unmatched_types: dict[str, int] = {}
    patch_headers = {**HEADERS, "Prefer": "return=minimal"}

    for product in all_products:
        brand_id    = (product.get("brand_id") or "").lower().strip()
        ml_category = product.get("ml_category") or ""
        garment_type = normalize_garment_type(ml_category)

        if not garment_type or (brand_id, garment_type) not in available_charts:
            # Track what we couldn't match for your info
            key = f"{brand_id}::{ml_category}"
            unmatched_types[key] = unmatched_types.get(key, 0) + 1
            continue

        chart_key = f"{brand_id}::{garment_type}"

        resp = requests.patch(
            products_url,
            headers=patch_headers,
            params={"id": f"eq.{product['id']}"},
            json={"size_chart_key": chart_key},
            timeout=15,
        )
        if resp.status_code not in (200, 204):
            print(f"  [WARN] Failed to update {product['id']}: {resp.status_code}")
        else:
            matched += 1

    print(f"\n  ✅ Linked {matched}/{len(all_products)} products to a size chart.")

    if unmatched_types:
        print(f"\n  ⚠️  {sum(unmatched_types.values())} products had no matching chart.")
        print("  Top unmatched brand::category combos (add them to size_charts_data.json):")
        sorted_unmatched = sorted(unmatched_types.items(), key=lambda x: -x[1])
        for combo, count in sorted_unmatched[:20]:
            print(f"    {combo:<50}  ({count} products)")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    op = sys.argv[1].lower() if len(sys.argv) > 1 else "both"

    if op in ("upload", "both"):
        upload_size_charts()

    if op in ("link", "both"):
        link_products_to_charts()

    if op not in ("upload", "link", "both"):
        print("Usage: python upload_size_charts.py [upload|link|both]")
        sys.exit(1)
