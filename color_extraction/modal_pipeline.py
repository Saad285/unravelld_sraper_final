"""
StyleScout — Garment Color Extraction Pipeline
================================================
Reads image_urls from Supabase, removes background/skin/hair via SegFormer,
runs K-means on the remaining garment pixels, writes dominant color(s) back.

Run locally:
    modal run modal_pipeline.py

Test on first 50 rows only:
    modal run modal_pipeline.py --test-mode
"""

import os
import io
import time
import json
import re
import colorsys
import requests
from pathlib import Path

# Load .env from the project root so the local entrypoint has Supabase credentials
# without needing to set environment variables manually in the shell.
_env_path = Path(__file__).parent.parent / ".env"
if _env_path.exists():
    with open(_env_path) as _f:
        for _line in _f:
            _line = _line.strip()
            if _line and not _line.startswith("#") and "=" in _line:
                _k, _v = _line.split("=", 1)
                os.environ.setdefault(_k.strip(), _v.strip())
import numpy as np
from PIL import Image

import modal

# NLP color extractor + XKCD nearest-neighbor namer — run both locally and in container
from color_extraction.fashion_colors import extract_color_from_text, nearest_xkcd_color

# ---------------------------------------------------------------------------
# Modal App setup
# ---------------------------------------------------------------------------
app = modal.App("stylescout-color-extraction")

# Docker image with everything the GPU container needs
pipeline_image = (
    modal.Image.debian_slim(python_version="3.11")
    .pip_install([
        "transformers>=4.40.0",
        "torch",
        "torchvision",
        "Pillow>=10.0.0",
        "numpy",
        "scikit-learn",
        "requests",
        "matplotlib",
        "scikit-image",
    ])
    # Bundle the color_extraction package so the container can import fashion_colors
    .add_local_python_source("color_extraction")
)

# Volume so the ~400 MB SegFormer weights are downloaded once and reused
# across all container cold-starts instead of re-downloading every time.
hf_cache_vol = modal.Volume.from_name("stylescout-hf-cache", create_if_missing=True)

# ---------------------------------------------------------------------------
# SegFormer label map (mattmdjaga/segformer_b2_clothes)
# ---------------------------------------------------------------------------
# 0=background  1=hat       2=hair      3=sunglasses  4=upper-clothes
# 5=skirt       6=pants     7=dress     8=belt        9=left-shoe
# 10=right-shoe 11=face     12=left-leg 13=right-leg  14=left-arm
# 15=right-arm  16=bag      17=scarf

# Labels we consider "garment" for each category bucket
GARMENT_LABELS = {
    "upper":           {4, 7, 17},     # shirts, tops, kurtas, dresses, blouses, scarfs/dupattas
    "lower":           {5, 6},         # skirts, trousers, jeans, shalwar
    "one_piece":       {7, 17},        # dresses, jumpsuits, gowns, dupattas
    "two_piece_upper": {4, 7, 17},     # upper garment of a suit + dupatta
    "two_piece_lower": {5, 6},         # lower garment of a suit
    "unknown":         {4, 5, 6, 7, 17}, # fallback — keep all garment classes
}

# Keywords used to map category → region bucket
UPPER_KEYWORDS    = {"top", "shirt", "kurta", "kameez", "blouse", "tee", "polo",
                     "hoodie", "sweatshirt", "jacket", "coat", "sweater", "cardigan",
                     "waistcoat", "tunic", "kurti"}
LOWER_KEYWORDS    = {"trouser", "pant", "jean", "shalwar", "bottom", "legging",
                     "shorts", "chino", "palazzo", "capri", "dhoti"}
ONE_PIECE_KEYWORDS= {"dress", "jumpsuit", "gown", "bodysuit", "romper", "playsuit", "frock"}
TWO_PIECE_KEYWORDS= {"suit", "3pc", "2pc", "unstitched", "coord", "set", "ensemble"}


def normalize_category(raw_category: str) -> str:
    """
    Map a raw category string to one of:
        upper | lower | one_piece | two_piece | unknown

    Stage A — known canonical values from GarmentClassifierML:
        'Top'       → upper
        'Bottom'    → lower
        'Full Suit' → two_piece
        'Footwear'  → unknown  (no garment to extract)
        'Accessory' → unknown  (no garment to extract)

    Stage B — keyword fallback for anything else.
    """
    if not raw_category or str(raw_category).strip().lower() in ("", "none", "null", "nan"):
        return "unknown"

    # Canonical exact matches (GarmentClassifierML outputs)
    canonical = {
        "top":       "upper",
        "bottom":    "lower",
        "full suit": "two_piece",
        "footwear":  "unknown",
        "accessory": "unknown",
    }
    normalized = re.sub(r"[^a-z0-9 ]", " ", str(raw_category).lower()).strip()
    normalized = re.sub(r"\s+", " ", normalized)

    if normalized in canonical:
        return canonical[normalized]

    # Keyword fallback — check each word token
    tokens = set(normalized.split())
    if tokens & UPPER_KEYWORDS:
        return "upper"
    if tokens & LOWER_KEYWORDS:
        return "lower"
    if tokens & ONE_PIECE_KEYWORDS:
        return "one_piece"
    if tokens & TWO_PIECE_KEYWORDS:
        return "two_piece"

    # Substring fallback for compound tags like "formal shirt - slim fit"
    for kw in UPPER_KEYWORDS:
        if kw in normalized:
            return "upper"
    for kw in LOWER_KEYWORDS:
        if kw in normalized:
            return "lower"
    for kw in ONE_PIECE_KEYWORDS:
        if kw in normalized:
            return "one_piece"
    for kw in TWO_PIECE_KEYWORDS:
        if kw in normalized:
            return "two_piece"

    return "unknown"


# ---------------------------------------------------------------------------
# Supabase REST helpers (no persistent DB connection — safe at scale)
# ---------------------------------------------------------------------------
def _supabase_headers() -> dict:
    key = os.environ.get("SUPABASE_SERVICE_KEY") or os.environ.get("SUPABASE_KEY")
    return {
        "apikey":        key,
        "Authorization": f"Bearer {key}",
        "Content-Type":  "application/json",
        "Prefer":        "return=minimal",
    }


def fetch_unprocessed_rows(supabase_url: str, limit: int, offset: int, brand_id: str = None) -> list[dict]:
    """
    Fetch rows still needing a color.

    Gated on BOTH colors_extracted_at IS NULL (idempotency -- don't reprocess
    rows this pipeline already finished) AND color_family IS NULL (respect
    the scraper's own color pipeline as authoritative -- CV/NLP-rescan here
    is a last resort only for rows that pipeline genuinely found nothing
    for, not a redundant re-check of rows it already colored).
    """
    url = f"{supabase_url}/rest/v1/stylescout_products"
    params = {
        "select":               "id,image_urls,color_images,category,title",
        "colors_extracted_at":  "is.null",
        "color_family":         "is.null",
        "limit":                str(limit),
        "offset":               str(offset),
    }
    if brand_id:
        params["brand_id"] = f"eq.{brand_id}"

    resp = requests.get(url, headers=_supabase_headers(), params=params, timeout=30)
    if resp.status_code >= 400:
        print(f"Supabase Error: {resp.text}")
    resp.raise_for_status()
    return resp.json()


def write_color_result(supabase_url: str, row_id: str, color_name: str, hex_code: str,
                       method: str = "cv"):
    """
    Write the extracted color into the existing color_family + dominant_hex columns.
    Also stamps colors_extracted_at for idempotency.
    dominant_colors is intentionally left null.
    """
    url = f"{supabase_url}/rest/v1/stylescout_products"
    params = {"id": f"eq.{row_id}"}
    payload = {
        "color_family":            color_name,
        "dominant_hex":            hex_code,
        "colors_extracted_at":     time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "color_needs_review":      None,
        "color_extraction_method": method,
    }
    resp = requests.patch(url, headers=_supabase_headers(),
                          params=params, json=payload, timeout=15)
    resp.raise_for_status()


def write_review_flag(supabase_url: str, row_id: str, reason: str):
    """Mark a row that couldn't be processed, for manual review."""
    url = f"{supabase_url}/rest/v1/stylescout_products"
    params = {"id": f"eq.{row_id}"}
    payload = {
        "colors_extracted_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "color_needs_review":  reason,
    }
    resp = requests.patch(url, headers=_supabase_headers(),
                          params=params, json=payload, timeout=15)
    resp.raise_for_status()


# ---------------------------------------------------------------------------
# K-means color extractor (CPU — cheap, no GPU needed)
# ---------------------------------------------------------------------------
def _rgb_to_hex(r: int, g: int, b: int) -> str:
    return f"#{int(r):02X}{int(g):02X}{int(b):02X}"


def extract_top_color(pixels_rgb: np.ndarray, k: int = 5) -> tuple[str, str]:
    """
    Run K-means on garment pixels in LAB space.
    Filters out extreme shadows/highlights, and merges perceptually similar clusters.
    Returns (color_name, hex) of the single most dominant color.
    """
    from sklearn.cluster import KMeans
    from skimage import color

    if len(pixels_rgb) < k:
        k = max(1, len(pixels_rgb))

    # 1. Convert pixels to LAB space for perceptually uniform clustering
    pixels_rgb_norm = np.clip(pixels_rgb / 255.0, 0, 1)
    pixels_lab = color.rgb2lab(pixels_rgb_norm)

    km = KMeans(n_clusters=k, random_state=42, n_init=10, max_iter=300)
    labels = km.fit_predict(pixels_lab)
    centers_lab = km.cluster_centers_

    # 2. Filter clusters (Shadows / Highlights)
    L_channel = centers_lab[:, 0]
    valid_mask = (L_channel >= 15) & (L_channel <= 90)
    if not np.any(valid_mask):
        valid_mask = np.ones(k, dtype=bool) # Fallback if everything is black/white

    # 3. Merge perceptually close clusters
    sizes = np.bincount(labels, minlength=k).astype(float)
    for i in range(k):
        if not valid_mask[i]: continue
        for j in range(i + 1, k):
            if not valid_mask[j]: continue
            lab_i = centers_lab[i].reshape(1, 3)
            lab_j = centers_lab[j].reshape(1, 3)
            dist = color.deltaE_ciede2000(lab_i, lab_j)[0]
            if dist < 5.0: # Perceptually very similar
                sizes[i] += sizes[j]
                valid_mask[j] = False

    # 4. Find the winner
    best_cluster = -1
    best_size = -1
    for i in range(k):
        if valid_mask[i] and sizes[i] > best_size:
            best_size = sizes[i]
            best_cluster = i

    # Convert winning center back to RGB
    winner_lab = centers_lab[best_cluster].reshape(1, 1, 3)
    winner_rgb = color.lab2rgb(winner_lab)[0, 0] * 255.0
    r, g, b = np.clip(winner_rgb, 0, 255).astype(int)

    hex_code = _rgb_to_hex(r, g, b)
    color_name, _ = nearest_xkcd_color(r, g, b)   # XKCD name for the extracted color

    return color_name, hex_code



# ---------------------------------------------------------------------------
# GPU container — SegFormer segmentation
# ---------------------------------------------------------------------------
@app.cls(
    gpu="T4",
    image=pipeline_image,
    volumes={"/root/.cache/huggingface": hf_cache_vol},
    secrets=[modal.Secret.from_dict({
        "SUPABASE_URL": os.environ.get("SUPABASE_URL", ""),
        "SUPABASE_SERVICE_KEY": os.environ.get("SUPABASE_SERVICE_KEY") or os.environ.get("SUPABASE_KEY", "")
    })],
    timeout=900,
)
class ColorExtractor:
    """
    Modal GPU class. Model loads ONCE per container via @modal.enter(),
    then process_batch() is called many times for different image batches.
    """

    @modal.enter()
    def load_model(self):
        import torch
        from transformers import SegformerImageProcessor, SegformerForSemanticSegmentation

        print("[ColorExtractor] Loading SegFormer model...")
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        self.processor = SegformerImageProcessor.from_pretrained(
            "mattmdjaga/segformer_b2_clothes"
        )
        self.model = SegformerForSemanticSegmentation.from_pretrained(
            "mattmdjaga/segformer_b2_clothes"
        ).to(self.device)
        self.model.eval()
        print(f"[ColorExtractor] Model ready on {self.device}")
        self.supabase_url = os.environ["SUPABASE_URL"]

    def _download_image(self, url: str, retries: int = 2) -> Image.Image | None:
        """Download image from URL with retries. Returns None on failure."""
        for attempt in range(retries + 1):
            try:
                resp = requests.get(url, timeout=15, stream=True)
                resp.raise_for_status()
                img = Image.open(io.BytesIO(resp.content)).convert("RGB")
                return img
            except Exception as e:
                if attempt == retries:
                    print(f"  [WARN] Failed to download {url}: {e}")
                    return None
                time.sleep(1.5 ** attempt)
        return None

    def _segment_batch(self, images: list[Image.Image]) -> list[np.ndarray]:
        """
        Run SegFormer on a list of PIL images.
        Returns one predicted label map (H×W numpy array) per image,
        each resized to its own image's exact dimensions.
        """
        import torch
        import torch.nn.functional as F

        inputs = self.processor(images=images, return_tensors="pt")
        inputs = {k: v.to(self.device) for k, v in inputs.items()}

        with torch.no_grad():
            logits = self.model(**inputs).logits  # (B, num_classes, H/4, W/4)

        # Upsample each image's logits to ITS OWN size individually.
        # Batch images can have different dimensions, so we cannot use a single
        # shared target size — that causes the boolean-index shape mismatch.
        pred_maps = []
        for i, img in enumerate(images):
            target_h, target_w = img.size[1], img.size[0]  # PIL: size = (W, H)
            single_logit = logits[i].unsqueeze(0)           # (1, C, h, w)
            upsampled = F.interpolate(
                single_logit,
                size=(target_h, target_w),
                mode="bilinear",
                align_corners=False,
            )
            pred_maps.append(upsampled.argmax(dim=1).squeeze(0).cpu().numpy())  # (H, W)

        return pred_maps

    @modal.method()
    def process_batch(self, rows: list[dict]) -> dict:
        """
        Process a batch of rows (each has id, image_url, category).
        Downloads images, segments, extracts colors, writes to Supabase.
        Returns a summary dict.
        """
        import torch

        SUB_BATCH = 16  # images per GPU forward pass
        ok, skipped, errored = 0, 0, 0

        # Resolve image URL from image_urls array
        def get_url(row):
            # 1. Try color_images -> prioritized mapped variant image
            raw_ci = row.get("color_images")
            if isinstance(raw_ci, str):
                try:
                    raw_ci = json.loads(raw_ci)
                except Exception:
                    pass
            if isinstance(raw_ci, dict) and raw_ci:
                for k, v in raw_ci.items():
                    if isinstance(v, list) and v:
                        return v[0]

            # 2. Fallback to image_urls
            raw = row.get("image_urls")
            if isinstance(raw, list) and raw:
                return raw[0]
            if isinstance(raw, str):
                try:
                    parsed = json.loads(raw)
                    if isinstance(parsed, list) and parsed:
                        return parsed[0]
                except Exception:
                    pass
                return raw
            return None

        valid_rows = []
        for row in rows:
            url = get_url(row)
            if not url:
                write_review_flag(self.supabase_url, row["id"], "no_image_url")
                skipped += 1
                continue
            row["_resolved_url"] = url

            # Stage 0 — normalize category
            region = normalize_category(row.get("category", ""))
            row["_region"] = region
            row["_labels"] = GARMENT_LABELS[region]
            valid_rows.append(row)

        # Process in sub-batches for GPU efficiency
        for batch_start in range(0, len(valid_rows), SUB_BATCH):
            sub_batch = valid_rows[batch_start: batch_start + SUB_BATCH]

            # Stage 1 — download images
            images_pil = []
            alive_rows = []
            for row in sub_batch:
                img = self._download_image(row["_resolved_url"])
                if img is None:
                    write_review_flag(self.supabase_url, row["id"], "download_failed")
                    skipped += 1
                else:
                    images_pil.append(img)
                    alive_rows.append(row)

            if not images_pil:
                continue

            # Stage 2 — GPU segmentation
            try:
                seg_maps = self._segment_batch(images_pil)
            except Exception as e:
                print(f"  [ERROR] Segmentation failed for sub-batch: {e}")
                for row in alive_rows:
                    write_review_flag(self.supabase_url, row["id"], f"segmentation_error:{e}")
                    errored += 1
                continue

            # Stage 3 — K-means on garment pixels + Stage 4 — write back
            for row, img_pil, seg_map in zip(alive_rows, images_pil, seg_maps):
                try:
                    img_np = np.array(img_pil)   # (H, W, 3) RGB

                    # 1. Flat lay detection
                    human_mask = (seg_map >= 11) & (seg_map <= 15)
                    human_pixels = np.sum(human_mask)
                    total_pixels = img_np.shape[0] * img_np.shape[1]
                    if human_pixels < total_pixels * 0.01:
                        write_review_flag(self.supabase_url, row["id"], "flat_lay")
                        skipped += 1
                        continue

                    # 2. Extract Colors
                    c_names = []
                    c_hexes = []

                    if row["_region"] == "two_piece":
                        # Process upper
                        mask_upper = np.zeros(seg_map.shape, dtype=bool)
                        for label_id in GARMENT_LABELS["two_piece_upper"]:
                            mask_upper |= (seg_map == label_id)
                        
                        mask_lower = np.zeros(seg_map.shape, dtype=bool)
                        for label_id in GARMENT_LABELS["two_piece_lower"]:
                            mask_lower |= (seg_map == label_id)
                            
                        pixels_upper = img_np[mask_upper]
                        pixels_lower = img_np[mask_lower]
                        
                        if len(pixels_upper) >= total_pixels * 0.05:
                            nm, hx = extract_top_color(pixels_upper.astype(float), k=5)
                            c_names.append(nm)
                            c_hexes.append(hx)
                        if len(pixels_lower) >= total_pixels * 0.05:
                            nm, hx = extract_top_color(pixels_lower.astype(float), k=5)
                            c_names.append(nm)
                            c_hexes.append(hx)
                    else:
                        garment_mask = np.zeros(seg_map.shape, dtype=bool)
                        for label_id in row["_labels"]:
                            garment_mask |= (seg_map == label_id)

                        garment_pixels = img_np[garment_mask]
                        if len(garment_pixels) >= total_pixels * 0.05:
                            nm, hx = extract_top_color(garment_pixels.astype(float), k=5)
                            c_names.append(nm)
                            c_hexes.append(hx)

                    if not c_names:
                        reason = f"low_garment_pixels:region={row['_region']}"
                        write_review_flag(self.supabase_url, row["id"], reason)
                        skipped += 1
                        continue

                    # Write back joined by comma
                    final_name = ", ".join(c_names)
                    final_hex = ",".join(c_hexes)
                    write_color_result(self.supabase_url, row["id"], final_name, final_hex)
                    ok += 1

                except Exception as e:
                    print(f"  [ERROR] Row {row['id']}: {e}")
                    write_review_flag(self.supabase_url, row["id"], f"processing_error:{e}")
                    errored += 1

        return {"ok": ok, "skipped": skipped, "errored": errored, "total": len(rows)}


# ---------------------------------------------------------------------------
# Local entrypoint — orchestrates the full 60k run
# ---------------------------------------------------------------------------
@app.local_entrypoint()
def main(test_mode: bool = False):
    """
    Hybrid NLP + Computer Vision color extraction.

    Stage 1 (local, free): NLP scan of product titles → instant color if found.
    Stage 2 (Modal GPU):   SegFormer segmentation + K-means for everything else.

    Usage:
        modal run color_extraction/modal_pipeline.py               # full run
        modal run color_extraction/modal_pipeline.py --test-mode   # first 200 rows
    """
    supabase_url = os.environ.get("SUPABASE_URL")
    supabase_key = os.environ.get("SUPABASE_SERVICE_KEY") or os.environ.get("SUPABASE_KEY")
    if not supabase_url or not supabase_key:
        raise RuntimeError(
            "Could not find SUPABASE_URL / SUPABASE_KEY in environment or .env file.\n"
            "Make sure your project root .env contains these values."
        )
    os.environ["SUPABASE_SERVICE_KEY"] = supabase_key

    # ── Fetch all unprocessed rows ─────────────────────────────────────────
    PAGE_SIZE = 1000
    all_rows: list[dict] = []
    offset = 0

    print("Fetching unprocessed rows from Supabase...")
    brand_filter = "cross_stitch" if test_mode else None
    while True:
        page = fetch_unprocessed_rows(supabase_url, limit=PAGE_SIZE, offset=offset, brand_id=brand_filter)

        if not page:
            break
        all_rows.extend(page)
        print(f"  Fetched {len(all_rows)} rows so far...")
        if len(page) < PAGE_SIZE:
            break
        offset += PAGE_SIZE
        if test_mode and len(all_rows) >= 200:
            all_rows = all_rows[:200]
            print("  [TEST MODE] Capped at 200 rows.")
            break

    print(f"\nTotal rows to process: {len(all_rows)}")
    if not all_rows:
        print("Nothing to do — all rows already have colors_extracted_at set.")
        return

    # ── STAGE 1: NLP Pre-Pass (runs locally, zero GPU cost) ───────────────
    print(f"\n{'='*60}")
    print("  STAGE 1 — NLP color extraction from product titles")
    print(f"{'='*60}")

    nlp_resolved:  list[dict] = []   # rows resolved by NLP
    cv_needed:     list[dict] = []   # rows that need GPU vision
    pattern_skip:  list[dict] = []   # patterned/multi-color items
    uncategorized: list[dict] = []   # no reliable apparel type -> CV mask would be unreliable, skip

    def _is_uncategorized(raw_category) -> bool:
        """True if the scraper's normalizer couldn't classify this product's apparel type.
        Without a real category, normalize_category() falls back to the broad 'unknown'
        region mask -- CV on that is a low-confidence guess, not worth the GPU spend."""
        if not raw_category:
            return True
        return str(raw_category).strip().lower() in ("", "uncategorized", "none", "null", "nan")

    for row in all_rows:
        title = row.get("title") or ""
        result = extract_color_from_text(title)

        if result is None:
            # No color keyword in title → would go to GPU, unless uncategorized
            if _is_uncategorized(row.get("category")):
                uncategorized.append(row)
            else:
                cv_needed.append(row)

        elif result.get("method") == "nlp_pattern_skip":
            # Title says "floral", "printed", etc. — even CV may be unreliable
            # We still send to CV so we at least get pixel-level colors,
            # unless there's no reliable category to build a garment mask from
            if _is_uncategorized(row.get("category")):
                uncategorized.append(row)
            else:
                row["_nlp_pattern"] = result.get("color_name", "pattern")
                cv_needed.append(row)

        else:
            # Color found in title — write immediately, skip GPU
            nlp_resolved.append((row, result))

    print(f"  NLP resolved : {len(nlp_resolved):,} rows  (writing directly to Supabase)")
    print(f"  Pattern items: {len(pattern_skip):,} rows  (sent to CV anyway)")
    print(f"  Uncategorized: {len(uncategorized):,} rows  (skipped -- no reliable category, not sent to CV)")
    print(f"  CV needed    : {len(cv_needed):,} rows  (going to GPU)")

    # Write NLP results immediately (no Modal, no GPU)
    nlp_ok = nlp_err = 0
    for row, color_result in nlp_resolved:
        try:
            write_color_result(
                    supabase_url, row["id"],
                    color_result["color_name"],
                    color_result["hex"],
                    method="nlp",
                )


            nlp_ok += 1
        except Exception as e:
            print(f"  [WARN] NLP write failed for {row['id']}: {e}")
            nlp_err += 1
            cv_needed.append(row)   # fall back to CV if write failed

    print(f"  NLP writes done: {nlp_ok:,} ok, {nlp_err:,} errors")

    # Flag uncategorized rows for review instead of leaving them stuck forever
    # (colors_extracted_at must be stamped so they aren't re-fetched every run)
    uncat_ok = 0
    for row in uncategorized:
        try:
            write_review_flag(supabase_url, row["id"], "uncategorized_skip_cv")
            uncat_ok += 1
        except Exception as e:
            print(f"  [WARN] Uncategorized flag write failed for {row['id']}: {e}")

    print(f"  Uncategorized flagged: {uncat_ok:,}/{len(uncategorized):,}")

    if not cv_needed:
        print("\nAll remaining rows resolved via NLP or skipped as uncategorized — no GPU work needed!")
        print(f"{'='*60}")
        print(f"  DONE  |  NLP: {nlp_ok:,}  Uncategorized: {uncat_ok:,}  CV: 0  "
              f"Total: {nlp_ok + uncat_ok:,}")
        print(f"{'='*60}")
        return

    # ── STAGE 2: GPU Vision (SegFormer + K-means) ─────────────────────────
    print(f"\n{'='*60}")
    print(f"  STAGE 2 — GPU segmentation + K-means for {len(cv_needed):,} rows")
    print(f"{'='*60}")

    from collections import Counter
    region_counts = Counter(normalize_category(r.get("category", "")) for r in cv_needed)
    print("\n  Category breakdown:")
    for region, count in sorted(region_counts.items()):
        print(f"    {region:12s}: {count:,}")

    BATCH_SIZE = 200
    batches = [cv_needed[i: i + BATCH_SIZE] for i in range(0, len(cv_needed), BATCH_SIZE)]
    print(f"\n  Dispatching {len(batches)} batches of up to {BATCH_SIZE} rows each...\n")

    extractor = ColorExtractor()
    total_ok = total_skipped = total_errored = 0

    for result in extractor.process_batch.map(batches, order_outputs=False):
        total_ok      += result["ok"]
        total_skipped += result["skipped"]
        total_errored += result["errored"]
        processed = total_ok + total_skipped + total_errored
        pct = processed / len(cv_needed) * 100
        print(f"  Progress: {processed:,}/{len(cv_needed):,} ({pct:.1f}%) "
              f"| ok={total_ok:,} skipped={total_skipped:,} errored={total_errored:,}")

    # ── Final summary ──────────────────────────────────────────────────────
    grand_total = nlp_ok + uncat_ok + total_ok + total_skipped + total_errored
    print(f"\n{'='*60}")
    print(f"  DONE")
    print(f"  NLP extracted (instant):    {nlp_ok:,}")
    print(f"  Uncategorized (skipped CV): {uncat_ok:,}")
    print(f"  CV  extracted (GPU):        {total_ok:,}")
    print(f"  Skipped (review needed):    {total_skipped:,}")
    print(f"  Errored:                    {total_errored:,}")
    print(f"  ─────────────────────────────")
    print(f"  Total processed:            {grand_total:,} / {len(all_rows):,}")
    print(f"{'='*60}")
