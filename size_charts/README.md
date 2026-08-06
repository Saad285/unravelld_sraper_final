# StyleScout — Size Charts System

Stores brand-specific size charts in Supabase and links every product to its correct chart automatically.

---

## What gets created

### New Supabase table: `brand_size_charts`

| Column | Type | Example |
|---|---|---|
| `brand_id` | VARCHAR | `"outfitters"` |
| `garment_type` | VARCHAR | `"jeans"` |
| `size_label` | VARCHAR | `"32"` |
| `sort_order` | INT | `3` |
| `measurements` | JSONB | `{"waist_in": 32, "hip_in": 40, ...}` |
| `unit` | VARCHAR | `"inches"` or `"cm"` |
| `notes` | TEXT | `"Add 1 inch for baggy fit"` |

### New column on `stylescout_products`

| Column | Example value |
|---|---|
| `size_chart_key` | `"outfitters::jeans"` |

Query the full size chart for any product:
```sql
SELECT p.title, s.size_label, s.measurements
FROM stylescout_products p
JOIN brand_size_charts s
  ON s.brand_id = split_part(p.size_chart_key, '::', 1)
 AND s.garment_type = split_part(p.size_chart_key, '::', 2)
WHERE p.id = '<product-id>'
ORDER BY s.sort_order;
```

---

## Step 1 — Run the SQL migration (once)

Supabase Dashboard → SQL Editor → paste and run:
```
size_charts/add_size_charts_schema.sql
```

---

## Step 2 — Fill in your size chart data

Open [`size_charts_data.json`](size_charts_data.json) and update/add your brand measurements.

**Structure:**
```json
{
  "brand_id_here": {
    "garment_type_here": {
      "unit": "cm",
      "notes": "optional fit note",
      "sizes": [
        {
          "label": "S",
          "sort_order": 1,
          "measurements": {
            "chest_cm": 91,
            "shoulder_cm": 43,
            "length_cm": 70
          }
        }
      ]
    }
  }
}
```

**Rules:**
- `brand_id` must match exactly what's in your `stylescout_products.brand_id` column
- `garment_type` should be one of: `shirt`, `kurta`, `jeans`, `trouser`, `dress`
- Add as many measurement keys as your brand chart provides — they're free-form JSONB
- Delete the `_instructions` block before uploading

---

## Step 3 — Upload charts to Supabase

```powershell
cd d:\FYP\StyleScout_latest\unravelld_sraper_final
python size_charts/upload_size_charts.py upload
```

---

## Step 4 — Link products to their charts

```powershell
python size_charts/upload_size_charts.py link
```

This scans all 60k products and sets `size_chart_key = "brand::garment_type"` on each one.
After running, it prints a list of brand+category combos that had **no matching chart** — use this to fill gaps in your JSON.

---

## Run both at once

```powershell
python size_charts/upload_size_charts.py both
```

---

## Adding a new brand later

1. Add the brand block to `size_charts_data.json`
2. Run `python size_charts/upload_size_charts.py both`

The upload uses **upsert** (update-or-insert), so re-running is safe and won't duplicate data.

---

## Querying in your frontend

Get the full size chart for a product:
```sql
SELECT size_label, measurements, unit, notes
FROM brand_size_charts
WHERE brand_id = 'outfitters'
  AND garment_type = 'jeans'
ORDER BY sort_order;
```

Get a specific size:
```sql
SELECT measurements
FROM brand_size_charts
WHERE brand_id = 'outfitters'
  AND garment_type = 'jeans'
  AND size_label = '32';
```
