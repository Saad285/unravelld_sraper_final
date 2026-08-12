-- ==============================================================================
-- StyleScout — Color Extraction Pipeline: schema migration
-- Run this once in Supabase Dashboard -> SQL Editor -> New Query
-- ==============================================================================

ALTER TABLE stylescout_products
    ADD COLUMN IF NOT EXISTS colors_extracted_at     TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS color_needs_review       TEXT,
    ADD COLUMN IF NOT EXISTS color_extraction_method  VARCHAR(50);

-- Used by modal_pipeline.py to skip rows already processed (idempotency)
-- and to pick up new/updated rows quickly.
CREATE INDEX IF NOT EXISTS idx_stylescout_colors_extracted_at
    ON stylescout_products(colors_extracted_at);
