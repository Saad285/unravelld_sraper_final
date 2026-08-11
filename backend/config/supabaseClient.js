const { createClient } = require('@supabase/supabase-js')

// Service-role client — used for signup/signin/signout/refresh and all
// onboarding data access. Bypasses Row Level Security, so this must only
// ever be used server-side (never shipped to the frontend).
const supabase = createClient(
  process.env.SUPABASE_URL,
  process.env.SUPABASE_KEY
)

// Anon client — required for resetPasswordForEmail (Supabase only allows
// this via the anon key, even server-side).
const supabaseAnon = createClient(
  process.env.SUPABASE_URL,
  process.env.SUPABASE_ANON_KEY || process.env.SUPABASE_KEY
)

module.exports = { supabase, supabaseAnon }
