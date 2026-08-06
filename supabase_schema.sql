-- ==============================================================================
-- StyleScout Pakistan - Supabase Schema Setup
-- Run this in your Supabase SQL Editor (Dashboard → SQL Editor → New Query)
-- ==============================================================================

-- Enable pgvector for embeddings (required for AI features)
CREATE EXTENSION IF NOT EXISTS vector;

-- ==============================================================================
-- PRODUCTS TABLE
-- ==============================================================================
CREATE TABLE IF NOT EXISTS stylescout_products (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    brand_id         VARCHAR(100)    NOT NULL,
    title            VARCHAR(255)    NOT NULL,
    product_url      TEXT            NOT NULL UNIQUE,
    image_urls       TEXT[]          NOT NULL DEFAULT '{}',
    current_price    DECIMAL(10, 2)  NOT NULL DEFAULT 0,
    original_price   DECIMAL(10, 2)  NOT NULL DEFAULT 0,
    price_to_market_ratio DECIMAL(5, 4),
    is_fake_discount BOOLEAN         DEFAULT FALSE,

    -- ML-enriched fields (filled by run_ml_pipeline.py after scraping)
    ml_gender        VARCHAR(50),
    ml_category      VARCHAR(50),
    ml_structure     VARCHAR(50),
    ml_color_family  VARCHAR(255),
    ml_dominant_hex  VARCHAR(255),

    -- Vector embeddings (filled by embedding pipeline)
    -- Uncomment these only after pgvector is confirmed enabled:
    -- visual_embedding VECTOR(512),   -- Marqo-FashionCLIP
    -- text_embedding   VECTOR(1536),  -- OpenAI text-embedding-3-small

    created_at       TIMESTAMPTZ     DEFAULT NOW(),
    updated_at       TIMESTAMPTZ     DEFAULT NOW()
);

-- Index for fast brand-level queries
CREATE INDEX IF NOT EXISTS idx_stylescout_brand_id ON stylescout_products(brand_id);
CREATE INDEX IF NOT EXISTS idx_stylescout_gender   ON stylescout_products(ml_gender);
CREATE INDEX IF NOT EXISTS idx_stylescout_category ON stylescout_products(ml_category);

-- Auto-update updated_at on row change
CREATE OR REPLACE FUNCTION update_updated_at_column()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE TRIGGER trg_stylescout_updated_at
    BEFORE UPDATE ON stylescout_products
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

-- ==============================================================================
-- USER MEMORY TABLE (for AI Stylist chatbot personalization)
-- ==============================================================================
CREATE TABLE IF NOT EXISTS stylescout_user_memory (
    id          UUID    PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id     VARCHAR(100) NOT NULL,
    memory_text TEXT         NOT NULL,
    -- memory_vector VECTOR(1536),   -- Uncomment after embedding pipeline
    created_at  TIMESTAMPTZ  DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_user_memory_user_id ON stylescout_user_memory(user_id);

-- ==============================================================================
-- VERIFY SETUP
-- ==============================================================================
SELECT 
    'stylescout_products' AS table_name,
    COUNT(*) AS row_count
FROM stylescout_products
UNION ALL
SELECT 
    'stylescout_user_memory',
    COUNT(*)
FROM stylescout_user_memory;
