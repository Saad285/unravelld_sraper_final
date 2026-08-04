-- ==============================================================================
-- StyleScout Pakistan - Supabase Vector Database Schema (pgvector)
-- ==============================================================================

CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS stylescout_products (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    
    brand_id VARCHAR(100) NOT NULL,
    title VARCHAR(255) NOT NULL,
    product_url TEXT NOT NULL UNIQUE,
    image_urls TEXT[] NOT NULL,
    current_price DECIMAL(10, 2) NOT NULL,
    original_price DECIMAL(10, 2) NOT NULL,
    price_to_market_ratio DECIMAL(5, 2),
    is_fake_discount BOOLEAN DEFAULT FALSE,
    
    ml_gender VARCHAR(50),
    ml_category VARCHAR(50),
    ml_structure VARCHAR(50),
    ml_color_family VARCHAR(50),
    ml_dominant_hex VARCHAR(7),
    
    -- Dual-Embedding Architecture
    visual_embedding VECTOR(512),   -- Marqo-FashionCLIP
    text_embedding VECTOR(1536),    -- OpenAI text-embedding-3-small
    
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- Indices for ultra-fast search
CREATE INDEX ON stylescout_products USING hnsw (visual_embedding vector_cosine_ops) WITH (m = 16, ef_construction = 64);
CREATE INDEX ON stylescout_products USING hnsw (text_embedding vector_cosine_ops) WITH (m = 16, ef_construction = 64);

-- ==============================================================================
-- HYBRID SEARCH FUNCTION (Text + Visual Combination)
-- ==============================================================================
CREATE OR REPLACE FUNCTION hybrid_match_products (
  visual_query VECTOR(512),
  text_query VECTOR(1536),
  visual_weight FLOAT,  -- e.g., 0.5 (50% importance to visual look)
  text_weight FLOAT,    -- e.g., 0.5 (50% importance to text context)
  match_count INT
)
RETURNS TABLE (
  id UUID,
  brand_id VARCHAR,
  title VARCHAR,
  product_url TEXT,
  image_urls TEXT[],
  current_price DECIMAL,
  combined_similarity FLOAT
)
LANGUAGE sql STABLE
AS $$
  SELECT
    id,
    brand_id,
    title,
    product_url,
    image_urls,
    current_price,
    -- Calculate combined similarity score (1.0 is a perfect match)
    (visual_weight * (1 - (stylescout_products.visual_embedding <=> visual_query))) +
    (text_weight * (1 - (stylescout_products.text_embedding <=> text_query))) AS combined_similarity
  FROM stylescout_products
  ORDER BY 
    -- Sort by combined distance (ascending)
    (visual_weight * (stylescout_products.visual_embedding <=> visual_query)) +
    (text_weight * (stylescout_products.text_embedding <=> text_query)) ASC
  LIMIT match_count;
$$;

-- ==============================================================================
-- AI STYLIST USER MEMORY (Long-Term Personalization via RAG)
-- ==============================================================================
CREATE TABLE IF NOT EXISTS stylescout_user_memory (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    user_id VARCHAR(100) NOT NULL,
    memory_text TEXT NOT NULL,  -- e.g., "User strictly wears size Medium", "User prefers lawn over khaddar"
    memory_vector VECTOR(1536), -- OpenAI text-embedding-3-small (1536 dimensions)
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- Index for fast user memory retrieval
CREATE INDEX ON stylescout_user_memory USING hnsw (memory_vector vector_cosine_ops) WITH (m = 16, ef_construction = 64);

-- Function to retrieve a specific user's stylistic preferences based on the current chat context
CREATE OR REPLACE FUNCTION get_user_context (
  query_vector VECTOR(1536),
  target_user_id VARCHAR,
  match_count INT
)
RETURNS TABLE (
  memory_text TEXT,
  similarity FLOAT
)
LANGUAGE sql STABLE
AS $$
  SELECT
    memory_text,
    1 - (stylescout_user_memory.memory_vector <=> query_vector) AS similarity
  FROM stylescout_user_memory
  WHERE user_id = target_user_id
  ORDER BY stylescout_user_memory.memory_vector <=> query_vector ASC
  LIMIT match_count;
$$;
