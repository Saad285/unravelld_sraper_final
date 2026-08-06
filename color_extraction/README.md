# StyleScout — Color Extraction Pipeline

Extracts dominant garment colors from product images at 60k-catalog scale using Modal (serverless GPU), SegFormer segmentation, and K-means clustering.

---

## What it does

```
Supabase (image_urls, ml_category)
    ↓
Download image
    ↓
SegFormer (GPU) — removes background, skin, hair, face → keeps garment pixels only
    ↓
K-means on garment pixels — finds dominant colors
    ↓
Write back to Supabase (dominant_colors JSONB, colors_extracted_at timestamp)
```

---

## Step 1 — Run the SQL migration (once)

Open **Supabase Dashboard → SQL Editor → New Query**, paste and run:

```
color_extraction/add_color_columns.sql
```

This adds three new columns to `stylescout_products`:
- `dominant_colors` — JSONB array of `{hex, weight, rank, region}` objects
- `colors_extracted_at` — timestamp (used as idempotency sentinel)
- `color_needs_review` — non-null if the row couldn't be processed (reason string)

---

## Step 2 — Install Modal CLI (once)

```powershell
pip install modal
```

---

## Step 3 — Configure your Modal token (once)

```powershell
modal token set --token-id ak-lvcI6x3bBeA9s3ycccgFQh --token-secret as-JhUdDWcSS907PBNeRtZELY
```

---

## Step 4 — Create the Supabase secret in Modal (once)

Modal containers need your Supabase credentials. This project is configured to automatically read them from your `.env` file at runtime!

Just make sure your `.env` file in the project root looks like this:
```env
SUPABASE_URL=<YOUR_SUPABASE_URL>
SUPABASE_KEY=<YOUR_SUPABASE_SERVICE_KEY>
```

---

## Step 5 — Run the pipeline

**Test first (200 rows only):**
```powershell
modal run color_extraction/modal_pipeline.py --test-mode
```

**Full 60k run:**
```powershell
modal run color_extraction/modal_pipeline.py
```

---

## What gets written to Supabase

Each processed row gets `dominant_colors` set to a JSON array like:

```json
[
  {"hex": "#C0392B", "weight": 0.52, "rank": 1, "region": "upper"},
  {"hex": "#2C3E50", "weight": 0.31, "rank": 2, "region": "upper"},
  {"hex": "#ECF0F1", "weight": 0.17, "rank": 3, "region": "upper"}
]
```

Rows that couldn't be processed (no image URL, download failed, no garment pixels found) get `color_needs_review` set with a reason string — you can query them with:

```sql
SELECT id, ml_category, color_needs_review
FROM stylescout_products
WHERE color_needs_review IS NOT NULL
ORDER BY color_needs_review;
```

---

## Re-running (idempotency)

The pipeline only fetches rows where `colors_extracted_at IS NULL`. Re-running after a partial failure is safe — it picks up exactly where it left off, skipping already-processed rows.

To reprocess a specific row:
```sql
UPDATE stylescout_products
SET colors_extracted_at = NULL, dominant_colors = NULL, color_needs_review = NULL
WHERE id = '<your-row-id>';
```

---

## Cost estimate (Modal)

| Step | GPU? | Time per image |
|---|---|---|
| Image download | CPU | ~0.3s |
| SegFormer segmentation | **T4 GPU** | ~0.08s (batched ×16) |
| K-means (5 clusters) | CPU | ~0.005s |
| Supabase write | CPU/network | ~0.1s |

At 60,000 images with 16-image GPU batches and ~200 parallel containers:
**Estimated wall time: 20–40 minutes. Estimated cost: $5–15 USD.**
