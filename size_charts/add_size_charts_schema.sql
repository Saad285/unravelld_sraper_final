-- ============================================================
-- StyleScout: Size Charts Schema
-- Run in Supabase Dashboard → SQL Editor → New Query
-- ============================================================

-- Main size chart definitions table
-- One row = one brand + garment_type + size_label combination
CREATE TABLE IF NOT EXISTS brand_size_charts (
    id              UUID            PRIMARY KEY DEFAULT gen_random_uuid(),
    brand_id        VARCHAR(100)    NOT NULL,       -- must match stylescout_products.brand_id exactly
    garment_type    VARCHAR(100)    NOT NULL,       -- e.g. "jeans", "shirt", "dress", "kurta"
    size_label      VARCHAR(20)     NOT NULL,       -- e.g. "XS", "S", "M", "L", "XL", "28", "30"
    sort_order      INT             NOT NULL DEFAULT 0,  -- for ordering sizes (XS=1, S=2, M=3...)
    measurements    JSONB           NOT NULL,       -- all measurements as key-value pairs
    unit            VARCHAR(10)     NOT NULL DEFAULT 'cm',
    notes           TEXT,                           -- optional e.g. "relaxed fit, add 1 inch"
    created_at      TIMESTAMPTZ     DEFAULT NOW(),
    updated_at      TIMESTAMPTZ     DEFAULT NOW(),

    UNIQUE (brand_id, garment_type, size_label)     -- no duplicate rows
);

-- Index for fast product→chart lookup
CREATE INDEX IF NOT EXISTS idx_size_chart_brand_type
    ON brand_size_charts (brand_id, garment_type);

-- Link products to their applicable size chart group
-- (instead of storing a row per size in the product, we store the chart "key")
ALTER TABLE stylescout_products
    ADD COLUMN IF NOT EXISTS size_chart_key VARCHAR(200);
    -- value will be "brand_id::garment_type", e.g. "outfitters::jeans"
    -- use this to query: SELECT * FROM brand_size_charts WHERE brand_id=? AND garment_type=?

CREATE INDEX IF NOT EXISTS idx_product_size_chart_key
    ON stylescout_products (size_chart_key)
    WHERE size_chart_key IS NOT NULL;

-- Auto-update updated_at
CREATE OR REPLACE TRIGGER trg_size_charts_updated_at
    BEFORE UPDATE ON brand_size_charts
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

-- Verify
SELECT 'brand_size_charts created. Total rows: ' || COUNT(*) FROM brand_size_charts;
