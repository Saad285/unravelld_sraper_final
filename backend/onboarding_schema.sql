-- ==============================================================================
-- StyleScout — User Onboarding Tables
-- Run this in: Supabase Dashboard → SQL Editor → New Query
-- ==============================================================================


-- ==============================================================================
-- 1. USER PROFILES TABLE
--    One row per user. Covers Steps 1 (Basics), 2 (Colors),
--    3 (Measurements), and 4 (Skin Tone) of the onboarding wizard.
-- ==============================================================================
CREATE TABLE IF NOT EXISTS user_profiles (
    -- Primary key — matches Supabase auth.users.id exactly
    user_id         UUID            PRIMARY KEY REFERENCES auth.users(id) ON DELETE CASCADE,

    -- ── Step 1: Basics ──────────────────────────────────────────────────────
    full_name       VARCHAR(150),
    age             SMALLINT        CHECK (age BETWEEN 1 AND 120),
    gender          VARCHAR(20)     CHECK (gender IN ('Female', 'Male', 'Other')),

    -- ── Step 2: Color Palette (exact hex codes, max 5 each) ─────────────────
    -- Stored as TEXT arrays of '#RRGGBB' strings, e.g. '{#FF5733,#1A2B3C}'
    favorite_colors TEXT[]          DEFAULT '{}' CHECK (array_length(favorite_colors, 1) <= 5),
    avoid_colors    TEXT[]          DEFAULT '{}' CHECK (array_length(avoid_colors,    1) <= 5),

    -- ── Step 3: Body Measurements ───────────────────────────────────────────
    height_cm       DECIMAL(5, 1)   CHECK (height_cm BETWEEN 120 AND 220),  -- e.g. 170.5
    waist_in        DECIMAL(5, 1)   CHECK (waist_in  BETWEEN 20  AND 60),   -- e.g. 32.5
    chest_in        DECIMAL(5, 1)   CHECK (chest_in  BETWEEN 26  AND 62),   -- e.g. 38.0
    inseam_in       DECIMAL(5, 1)   CHECK (inseam_in BETWEEN 24  AND 38),   -- e.g. 30.0

    -- ── Step 4: Skin Tone ───────────────────────────────────────────────────
    -- Dominant skin hex extracted from selfie, e.g. '#D4956A'
    skin_tone_hex   CHAR(7)         CHECK (skin_tone_hex ~ '^#[0-9A-Fa-f]{6}$'),

    -- ── Metadata ────────────────────────────────────────────────────────────
    onboarding_complete BOOLEAN     DEFAULT FALSE,  -- set TRUE when step 5 done
    created_at      TIMESTAMPTZ     DEFAULT NOW(),
    updated_at      TIMESTAMPTZ     DEFAULT NOW()
);


-- ==============================================================================
-- 2. FAMILY MEMBERS TABLE
--    Multiple rows per user. Covers Step 5 (Family Builder).
-- ==============================================================================
CREATE TABLE IF NOT EXISTS family_members (
    id              UUID            PRIMARY KEY DEFAULT gen_random_uuid(),

    -- Foreign key to user_profiles (and cascades if user is deleted)
    user_id         UUID            NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,

    name            VARCHAR(100)    NOT NULL,
    relationship    VARCHAR(20)     NOT NULL CHECK (relationship IN ('Spouse', 'Child', 'Sibling')),

    created_at      TIMESTAMPTZ     DEFAULT NOW()
);


-- ==============================================================================
-- Indexes
-- ==============================================================================
CREATE INDEX IF NOT EXISTS idx_family_members_user_id ON family_members(user_id);


-- ==============================================================================
-- Auto-update updated_at on user_profiles row change
-- ==============================================================================
CREATE OR REPLACE FUNCTION update_user_profiles_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE TRIGGER trg_user_profiles_updated_at
    BEFORE UPDATE ON user_profiles
    FOR EACH ROW EXECUTE FUNCTION update_user_profiles_updated_at();


-- ==============================================================================
-- Row Level Security (RLS) — users can only read/write their own rows
-- ==============================================================================
ALTER TABLE user_profiles  ENABLE ROW LEVEL SECURITY;
ALTER TABLE family_members ENABLE ROW LEVEL SECURITY;

-- user_profiles policies
CREATE POLICY "Users can view own profile"
    ON user_profiles FOR SELECT
    USING (auth.uid() = user_id);

CREATE POLICY "Users can insert own profile"
    ON user_profiles FOR INSERT
    WITH CHECK (auth.uid() = user_id);

CREATE POLICY "Users can update own profile"
    ON user_profiles FOR UPDATE
    USING (auth.uid() = user_id);

-- family_members policies
CREATE POLICY "Users can view own family members"
    ON family_members FOR SELECT
    USING (auth.uid() = user_id);

CREATE POLICY "Users can insert own family members"
    ON family_members FOR INSERT
    WITH CHECK (auth.uid() = user_id);

CREATE POLICY "Users can delete own family members"
    ON family_members FOR DELETE
    USING (auth.uid() = user_id);


-- ==============================================================================
-- Verify
-- ==============================================================================
SELECT table_name, obj_description(oid) AS description
FROM information_schema.tables
JOIN pg_class ON relname = table_name
WHERE table_name IN ('user_profiles', 'family_members')
  AND table_schema = 'public';
